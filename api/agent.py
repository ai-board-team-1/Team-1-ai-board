"""요청을 분류하고, 게시판 질문은 RAG로, 나머지는 MCP tool을 골라 부르며 답하는 Agent API. 로그는 logs/agent.jsonl에 남긴다."""
import asyncio
import json
import uuid
from datetime import datetime
from pathlib import Path

from flask import Blueprint, jsonify, request
from mcp import Client
from openai import OpenAIError

import mcp_server
from api.ai import AI_PROVIDERS, chat, chat_with_tools
from api.rag import ask_rag
from prompts import AGENT_SYSTEM, CLASSIFY_SYSTEM, OTHER_ANSWER, TYPE_INSTRUCTIONS

bp = Blueprint("agent", __name__, url_prefix="/api/agent")

MAX_STEPS = 6
LOG_PATH = Path(__file__).parent.parent / "logs" / "agent.jsonl"

# 유형마다 LLM에게 보여 줄 tool. board_qa는 반복문 없이 ask_rag를 한 번 부른다
REQUEST_TYPES = {
    "board_qa": [],
    "duplicate_check": ["detect_duplicate", "get_post", "suggest_tags"],
    "writing_help": ["suggest_tags", "detect_duplicate"],
    "thread_summary": ["get_post", "search_posts"],
}


def log(run_id, event, **fields):
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    row = {"time": datetime.now().isoformat(timespec="seconds"), "run_id": run_id, "event": event, **fields}
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def classify_request(text, provider, history=()):
    content = chat([{"role": "system", "content": CLASSIFY_SYSTEM}, *history, {"role": "user", "content": text}],
                   provider, json_mode=True)
    try:
        request_type = json.loads(content).get("type")
    except (TypeError, json.JSONDecodeError, AttributeError):
        request_type = None
    # 목록에 없는 값이면 가장 넓은 유형으로
    return request_type if request_type == "other" or request_type in REQUEST_TYPES else "board_qa"


async def run_agent(text, request_type=None, provider="openai", history=()):
    run_id = uuid.uuid4().hex[:8]
    log(run_id, "start", request=text, provider=provider)
    if request_type is None:
        request_type = classify_request(text, provider, history)
    log(run_id, "classified", request_type=request_type)
    if request_type == "other":
        log(run_id, "end", stop_reason="out_of_scope")
        return {"answer": OTHER_ANSWER, "request_type": "other", "related_posts": [], "used_tools": [],
                "stop_reason": "out_of_scope", "run_id": run_id}
    if request_type == "board_qa":
        rag_result, query = ask_rag(text, provider, history)
        used_tools = [{"name": "rag_search", "arguments": {"question": query}, "ok": True}]
        log(run_id, "tool", step=0, name="rag_search", arguments={"question": query}, ok=True,
            output=json.dumps(rag_result["sources"], ensure_ascii=False)[:300])
        log(run_id, "end", stop_reason="answer", used_tools=["rag_search"])
        return {"answer": rag_result["answer"], "request_type": "board_qa", "related_posts": rag_result["sources"],
                "used_tools": used_tools, "stop_reason": "answer", "run_id": run_id}

    allowed = REQUEST_TYPES[request_type]
    messages = [{"role": "system", "content": AGENT_SYSTEM + "\n" + TYPE_INSTRUCTIONS[request_type]},
                *history, {"role": "user", "content": text}]
    used_tools, called, related_posts = [], set(), []
    async with Client(mcp_server.board) as client:
        tools = [
            {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
            for t in (await client.list_tools()).tools if t.name in allowed
        ]
        for step in range(MAX_STEPS):
            reply = chat_with_tools(messages, tools, provider)
            if not reply["tool_calls"]:
                stop_reason = "answer"
                try:
                    result = json.loads(reply["content"])
                except (TypeError, json.JSONDecodeError):
                    result = None
                if not isinstance(result, dict):
                    result = {"answer": reply["content"]}
                break
            messages.append(reply["message"])
            for call in reply["tool_calls"]:
                key = call["name"] + json.dumps(call["arguments"], sort_keys=True)
                if key in called:
                    ok, output = False, "오류: 이미 같은 인자로 부른 tool입니다. 앞의 결과를 쓰거나 다른 방법을 쓰세요."
                else:
                    called.add(key)
                    res = await client.call_tool(call["name"], call["arguments"])
                    ok = not res.is_error
                    output = res.content[0].text if ok else "오류: " + res.content[0].text
                    used_tools.append({"name": call["name"], "arguments": call["arguments"], "ok": ok})
                    # 글 번호와 제목은 LLM이 옮겨 적지 않고 tool 결과에서 가져온다
                    if ok and call["name"] == "detect_duplicate":
                        related_posts = res.structured_content["candidates"]
                    if ok and call["name"] == "get_post" and request_type == "thread_summary":
                        post = {"id": res.structured_content["id"], "title": res.structured_content["title"]}
                        if post not in related_posts:
                            related_posts.append(post)
                log(run_id, "tool", step=step, name=call["name"], arguments=call["arguments"], ok=ok,
                    output=output[:300])
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": output})
        else:
            stop_reason = "max_steps"
            result = {"answer": f"{MAX_STEPS}번 안에 답을 마치지 못했습니다. 요청을 더 구체적으로 적어 주세요."}

    log(run_id, "end", stop_reason=stop_reason, used_tools=[t["name"] for t in used_tools])
    return {**result, "request_type": request_type, "related_posts": related_posts, "used_tools": used_tools,
            "stop_reason": stop_reason, "run_id": run_id}


@bp.post("/run")
def run():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    text = data.get("request")
    if not isinstance(text, str) or not text.strip():
        return jsonify(error="request가 비어 있습니다"), 400
    provider = data.get("provider", "openai")
    if not isinstance(provider, str) or provider not in AI_PROVIDERS:
        return jsonify(error="provider는 openai 또는 gemini입니다"), 400
    history = data.get("history", [])
    if not isinstance(history, list) or not all(
        isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        for m in history
    ):
        return jsonify(error="history 형식이 틀렸습니다"), 400
    history = [{"role": m["role"], "content": m["content"]} for m in history[-6:]]
    request_type = data.get("type")
    if request_type is not None and request_type not in REQUEST_TYPES:
        return jsonify(error="type은 " + ", ".join(REQUEST_TYPES) + " 중 하나입니다"), 400
    try:
        result = asyncio.run(run_agent(text, request_type, provider, history))
    except OpenAIError:
        return jsonify(error="AI 응답을 받지 못했습니다"), 502
    return jsonify(result)
