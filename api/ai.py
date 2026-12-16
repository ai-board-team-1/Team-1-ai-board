"""AI API에 messages를 보내고 답을 받아 오는 API."""
import json
import os

from flask import Blueprint, jsonify, request
from openai import OpenAI, OpenAIError

from db import db

bp = Blueprint("ai", __name__, url_prefix="/api/ai")

# Gemini도 OpenAI 호환 주소가 있어서 openai 패키지 하나로 둘 다 부른다.
AI_PROVIDERS = {
    "openai": {"api_key": "OPENAI_API_KEY", "base_url": None, "model": "gpt-6-luna"},
    "gemini": {
        "api_key": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.5-flash-lite",
    },
}


def chat(messages, provider="openai", json_mode=False):
    conf = AI_PROVIDERS[provider]
    client = OpenAI(api_key=os.environ[conf["api_key"]], base_url=conf["base_url"])
    options = {"response_format": {"type": "json_object"}} if json_mode else {}
    res = client.chat.completions.create(model=conf["model"], messages=messages, **options)
    return res.choices[0].message.content


def chat_with_tools(messages, tools, provider="openai"):
    """tool 호출까지 dict로 돌려준다. arguments는 미리 json으로 푼다. 최종 답은 JSON으로 받는다.
    message는 다음 회차에 그대로 되돌려 넣을 원본이다. Gemini는 tool 호출에 붙인 thought_signature가 빠지면 400을 낸다."""
    conf = AI_PROVIDERS[provider]
    client = OpenAI(api_key=os.environ[conf["api_key"]], base_url=conf["base_url"])
    # gpt-6-luna는 tools를 함께 보낼 때 reasoning_effort="none"이 필요하다
    options = {"reasoning_effort": "none" if provider == "openai" else "high"}
    res = client.chat.completions.create(
        model=conf["model"], messages=messages, tools=tools,
        response_format={"type": "json_object"}, **options,
    )
    message = res.choices[0].message
    calls = [
        {"id": c.id, "name": c.function.name, "arguments": json.loads(c.function.arguments or "{}")}
        for c in message.tool_calls or []
    ]
    return {"content": message.content, "tool_calls": calls, "message": message.model_dump(exclude_none=True)}


def ask_ai(prompt, provider="openai"):
    return chat([{"role": "user", "content": prompt}], provider)


def summary_prompt(post):
    comments = "\n".join(f"{c['author']}: {c['body']}" for c in post["comments"])
    return (
        f"제목: {post['title']}\n"
        f"본문: {post['body']}\n"
        f"댓글:\n{comments}\n\n"
        "본문 요지와 댓글 토론 흐름을 한국어 3~5줄로 요약하라."
    )


@bp.post("/summary")
def ai_summary():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    post_id = data.get("post_id")
    if not isinstance(post_id, int) or isinstance(post_id, bool):
        return jsonify(error="post_id는 정수입니다"), 400
    provider = data.get("provider", "openai")
    if not isinstance(provider, str) or provider not in AI_PROVIDERS:
        return jsonify(error="provider는 openai 또는 gemini입니다"), 400
    post = db.posts.find_one({"_id": post_id})
    if post is None:
        return jsonify(error="게시글이 없습니다"), 404
    try:
        summary = ask_ai(summary_prompt(post), provider)
    except OpenAIError:
        return jsonify(error="AI 응답을 받지 못했습니다"), 502
    return jsonify(provider=provider, summary=summary)
