import json

import pytest
from openai import OpenAIError

from api import rag as rag_api
from app import app

TITLE = "컨텍스트 스위칭은 왜 느린가요?"
HITS = [
    {"post_id": 8, "kind": "body", "seq": 0, "score": 0.55, "text": f"제목: {TITLE}\n본문"},
    {"post_id": 8, "kind": "comment", "seq": 0, "score": 0.5, "text": f"제목: {TITLE}\n댓글"},
]


@pytest.fixture
def client(monkeypatch):
    test_db = rag_api.db.client["mini_board_test"]
    monkeypatch.setattr(rag_api, "db", test_db)
    test_db.posts.insert_one({
        "_id": 8, "title": TITLE, "body": "본문", "author": "student01",
        "tags": ["운영체제"], "comments": [], "created_at": "2026-08-05T09:30:00",
    })
    yield app.test_client()
    test_db.client.drop_database("mini_board_test")


def test_ask_returns_answer_and_sources(client, monkeypatch):
    seen = {}
    monkeypatch.setattr(rag_api.rag, "retrieve", lambda query: HITS)

    def fake_chat(messages, provider="openai", json_mode=False):
        seen.update(messages=messages, provider=provider, json_mode=json_mode)
        return json.dumps({"answer": "TLB를 비워야 해서", "used_ids": [8]})

    monkeypatch.setattr(rag_api, "chat", fake_chat)
    res = client.post("/api/rag/ask", json={"question": "문맥 교환 비용은 왜 큰가요?"})
    assert res.status_code == 200
    assert res.get_json() == {
        "answer": "TLB를 비워야 해서",
        "grounded": True,
        "sources": [{"id": 8, "title": TITLE}],
    }
    assert seen["provider"] == "openai"
    assert seen["json_mode"] is True
    assert seen["messages"][0]["role"] == "system"
    prompt = seen["messages"][-1]["content"]
    assert prompt.startswith("<참고 게시글>")
    assert f"[게시글 #8 | {TITLE} | 본문]" in prompt
    assert f"[게시글 #8 | {TITLE} | 댓글]" in prompt
    assert prompt.endswith("질문: 문맥 교환 비용은 왜 큰가요?")


def test_ask_without_hits_calls_llm_without_context(client, monkeypatch):
    calls = []
    monkeypatch.setattr(rag_api.rag, "retrieve", lambda query: [])

    def fake_chat(messages, provider="openai", json_mode=False):
        calls.append((messages, json_mode))
        return "안녕하세요. 게시판에 대해 궁금한 것을 물어보세요."

    monkeypatch.setattr(rag_api, "chat", fake_chat)
    res = client.post("/api/rag/ask", json={"question": "안녕"})
    assert res.status_code == 200
    assert res.get_json() == {
        "answer": "안녕하세요. 게시판에 대해 궁금한 것을 물어보세요.",
        "sources": [],
        "grounded": False,
    }
    messages, json_mode = calls[0]
    assert messages[0]["content"] == rag_api.NO_HIT_SYSTEM
    assert messages[-1] == {"role": "user", "content": "안녕"}
    assert "<참고 게시글>" not in messages[-1]["content"]
    assert json_mode is False


def test_ask_searches_with_previous_question_and_sends_recent_history(client, monkeypatch):
    seen = {}

    def fake_retrieve(query):
        seen["query"] = query
        return HITS

    def fake_chat(messages, provider="openai", json_mode=False):
        seen["messages"] = messages
        return json.dumps({"answer": "TLB 때문입니다.", "used_ids": [8]})

    monkeypatch.setattr(rag_api.rag, "retrieve", fake_retrieve)
    monkeypatch.setattr(rag_api, "chat", fake_chat)
    history = [
        {"role": "user", "content": "컨텍스트 스위칭은 왜 느린가요?"},
        {"role": "assistant", "content": "TLB 때문입니다.", "extra": "무시"},
    ]
    res = client.post("/api/rag/ask", json={"question": "그 글 댓글은 뭐라고 했어?", "history": history})
    assert res.status_code == 200
    assert seen["query"] == "컨텍스트 스위칭은 왜 느린가요?\n그 글 댓글은 뭐라고 했어?"
    # 허용된 키만 복사해서 보낸다
    assert seen["messages"][1:3] == [
        {"role": "user", "content": "컨텍스트 스위칭은 왜 느린가요?"},
        {"role": "assistant", "content": "TLB 때문입니다."},
    ]


def test_ask_non_json_answer(client, monkeypatch):
    monkeypatch.setattr(rag_api.rag, "retrieve", lambda query: HITS)
    monkeypatch.setattr(rag_api, "chat", lambda *args, **kwargs: "그냥 글")
    res = client.post("/api/rag/ask", json={"question": "q"})
    assert res.get_json() == {"answer": "그냥 글", "sources": [], "grounded": False}


def test_ask_ignores_unsearched_used_ids(client, monkeypatch):
    monkeypatch.setattr(rag_api.rag, "retrieve", lambda query: HITS)
    monkeypatch.setattr(rag_api, "chat", lambda *args, **kwargs: json.dumps({"answer": "지어냄", "used_ids": [999]}))
    res = client.post("/api/rag/ask", json={"question": "q"})
    assert res.get_json() == {"answer": "지어냄", "sources": [], "grounded": False}


@pytest.mark.parametrize("body", [{}, {"question": ""}, {"question": "  "}, {"question": 3}, []])
def test_ask_question_validation(client, body):
    res = client.post("/api/rag/ask", json=body)
    assert res.status_code == 400
    assert res.get_json() == {"error": "question이 비어 있습니다"}


def test_ask_provider_validation(client):
    for provider in ["x", 3, None]:
        res = client.post("/api/rag/ask", json={"question": "q", "provider": provider})
        assert res.status_code == 400
        assert res.get_json() == {"error": "provider는 openai 또는 gemini입니다"}


def test_ask_history_validation(client):
    for history in [
        "x",
        None,
        [1],
        [{"role": "system", "content": "x"}],
        [{"role": "user"}],
        [{"role": "user", "content": 3}],
    ]:
        res = client.post("/api/rag/ask", json={"question": "q", "history": history})
        assert res.status_code == 400
        assert res.get_json() == {"error": "history 형식이 틀렸습니다"}


def test_ask_llm_failure(client, monkeypatch):
    monkeypatch.setattr(rag_api.rag, "retrieve", lambda query: HITS)

    def fail(*args, **kwargs):
        raise OpenAIError("연결 실패")

    monkeypatch.setattr(rag_api, "chat", fail)
    res = client.post("/api/rag/ask", json={"question": "q"})
    assert res.status_code == 502
    assert res.get_json() == {"error": "AI 응답을 받지 못했습니다"}
