"""LLM은 가짜로, MCP tool은 진짜(테스트 DB)로 Agent 반복문을 검사한다."""
import asyncio
import json

import pytest

from api import agent
from app import app
from prompts import OTHER_ANSWER


@pytest.fixture(autouse=True)
def agent_log(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "LOG_PATH", tmp_path / "agent.jsonl")
    return tmp_path / "agent.jsonl"


def make_fake_llm(monkeypatch, scripted):
    """미리 적은 응답을 하나씩 꺼내 주고, 받은 messages를 그 순간의 복사본으로 남긴다."""
    received = []

    def fake(messages, tools, provider="openai"):
        received.append(list(messages))
        return scripted.pop(0)

    monkeypatch.setattr(agent, "chat_with_tools", fake)
    return received


def call(name, arguments, call_id="c1"):
    message = {"role": "assistant", "tool_calls": [
        {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
    ]}
    return {"content": None, "tool_calls": [{"id": call_id, "name": name, "arguments": arguments}], "message": message}


def answer(text):
    return {"content": json.dumps({"answer": text}, ensure_ascii=False), "tool_calls": []}


def run(text="1번 글 정리해 줘", request_type="thread_summary"):
    return asyncio.run(agent.run_agent(text, request_type))


def test_tool_then_answer(board_db, monkeypatch, agent_log):
    received = make_fake_llm(monkeypatch, [call("get_post", {"post_id": 1}), answer("첫 글 요약")])
    result = run()
    assert result["answer"] == "첫 글 요약"
    assert result["stop_reason"] == "answer"
    assert result["used_tools"] == [{"name": "get_post", "arguments": {"post_id": 1}, "ok": True}]
    tool_row = received[1][-1]
    assert tool_row["role"] == "tool" and "첫 글" in tool_row["content"]
    events = [json.loads(line)["event"] for line in agent_log.read_text(encoding="utf-8").splitlines()]
    assert events == ["start", "classified", "tool", "end"]


def test_tool_error_goes_to_llm(board_db, monkeypatch):
    received = make_fake_llm(monkeypatch, [call("get_post", {"post_id": 999}), answer("999번 글이 없습니다")])
    result = run()
    assert result["used_tools"][0]["ok"] is False
    assert received[1][-1]["content"].startswith("오류:")
    assert result["stop_reason"] == "answer"


def test_same_call_not_run_twice(board_db, monkeypatch):
    received = make_fake_llm(monkeypatch, [
        call("get_post", {"post_id": 1}, "c1"),
        call("get_post", {"post_id": 1}, "c2"),
        answer("끝"),
    ])
    result = run()
    assert len(result["used_tools"]) == 1
    assert "이미 같은 인자로" in received[2][-1]["content"]


def test_stops_at_max_steps(board_db, monkeypatch):
    received = make_fake_llm(monkeypatch, [
        call("search_posts", {"query": f"q{i}"}, f"c{i}") for i in range(agent.MAX_STEPS)
    ])
    result = run()
    assert len(received) == agent.MAX_STEPS
    assert result["stop_reason"] == "max_steps"


def test_out_of_scope_skips_loop(monkeypatch):
    monkeypatch.setattr(agent, "chat", lambda messages, provider, json_mode=False: '{"type": "other"}')
    received = make_fake_llm(monkeypatch, [])
    result = run("오늘 점심 뭐 먹지?", None)
    assert result["answer"] == OTHER_ANSWER
    assert result["request_type"] == "other"
    assert received == []


def test_history_reaches_classify_and_loop(board_db, monkeypatch):
    classified = []
    monkeypatch.setattr(agent, "chat", lambda messages, provider, json_mode=False:
                        classified.append(messages) or '{"type": "thread_summary"}')
    received = make_fake_llm(monkeypatch, [answer("댓글 정리")])
    history = [{"role": "user", "content": "1번 글 보여 줘"}, {"role": "assistant", "content": "첫 글입니다"}]
    res = app.test_client().post("/api/agent/run", json={"request": "그 글 댓글은?", "history": history})
    assert res.status_code == 200
    assert classified[0][1:3] == history
    assert received[0][1:3] == history


def test_bad_history_is_400():
    res = app.test_client().post("/api/agent/run", json={"request": "q", "history": [{"role": "system", "content": "x"}]})
    assert res.status_code == 400


def test_board_qa_uses_rag_once(monkeypatch, agent_log):
    calls = []

    def fake_ask_rag(question, provider="openai", history=()):
        calls.append(question)
        return {"answer": "근거 답", "sources": [{"id": 18, "title": "t"}], "grounded": True}, question

    monkeypatch.setattr(agent, "ask_rag", fake_ask_rag)
    received = make_fake_llm(monkeypatch, [])
    result = run("문맥 교환 비용은?", "board_qa")
    assert calls == ["문맥 교환 비용은?"] and received == []
    assert result["answer"] == "근거 답"
    assert result["related_posts"] == [{"id": 18, "title": "t"}]
    assert result["used_tools"] == [{"name": "rag_search", "arguments": {"question": "문맥 교환 비용은?"}, "ok": True}]
    events = [json.loads(line)["event"] for line in agent_log.read_text(encoding="utf-8").splitlines()]
    assert events == ["start", "classified", "tool", "end"]


def test_thread_summary_links_read_post(board_db, monkeypatch):
    make_fake_llm(monkeypatch, [call("get_post", {"post_id": 1}), answer("요약")])
    assert run()["related_posts"] == [{"id": 1, "title": "첫 글"}]
