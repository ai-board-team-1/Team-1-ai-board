import pytest

from api import ai, posts
from app import app


@pytest.fixture
def client(monkeypatch):
    # 실제 mini_board DB 대신 테스트용 DB를 쓰고, 끝나면 지운다.
    test_db = posts.db.client["mini_board_test"]
    monkeypatch.setattr(posts, "db", test_db)
    monkeypatch.setattr(ai, "db", test_db)
    test_db.posts.insert_one({
        "_id": 1, "title": "첫 글", "body": "본문", "author": "student01",
        "tags": ["test"], "comments": [], "created_at": "2026-08-05T09:30:00",
    })
    test_db.counters.insert_one({"_id": "posts", "seq": 1})
    yield app.test_client()
    test_db.client.drop_database("mini_board_test")


def test_list_posts(client):
    res = client.get("/api/posts").get_json()
    assert [p["id"] for p in res] == [1]
    assert set(res[0]) == {"id", "title", "author", "tags", "created_at"}


def test_get_post(client):
    assert client.get("/api/posts/1").get_json()["body"] == "본문"
    assert client.get("/api/posts/999").status_code == 404


def test_create_post_gets_next_id(client):
    res = client.post("/api/posts", json={"title": "새 글", "body": "내용", "author": "a", "tags": ["x"]})
    assert res.status_code == 201
    assert res.get_json()["id"] == 2
    assert client.get("/api/posts/2").get_json()["title"] == "새 글"


def test_add_comment(client):
    res = client.post("/api/posts/1/comments", json={"author": "b", "body": "댓글"})
    assert res.status_code == 201
    comments = client.get("/api/posts/1").get_json()["comments"]
    assert [c["body"] for c in comments] == ["댓글"]
    assert client.post("/api/posts/999/comments", json={"author": "b", "body": "x"}).status_code == 404


def test_ai_ask(client, monkeypatch):
    monkeypatch.setattr(ai, "ask_ai", lambda prompt, provider: f"{provider}:{prompt}")
    assert client.post("/api/ai/ask", json={"prompt": "hi"}).get_json()["answer"] == "openai:hi"
    assert client.post("/api/ai/ask", json={"prompt": "hi", "provider": "gemini"}).get_json()["answer"] == "gemini:hi"
    assert client.post("/api/ai/ask", json={"prompt": "hi", "provider": "x"}).status_code == 400


def test_ai_summary(client, monkeypatch):
    prompts = []
    monkeypatch.setattr(ai, "ask_ai", lambda prompt, provider: prompts.append(prompt) or "요약")
    client.post("/api/posts/1/comments", json={"author": "b", "body": "댓글 내용"})
    res = client.post("/api/ai/summary", json={"post_id": 1, "provider": "gemini"})
    assert res.status_code == 200
    assert res.get_json() == {"provider": "gemini", "summary": "요약"}
    prompt = prompts[0]
    assert "제목: 첫 글" in prompt
    assert "본문: 본문" in prompt
    assert "b: 댓글 내용" in prompt
    assert client.post("/api/ai/summary", json={"post_id": 999}).status_code == 404
    assert client.post("/api/ai/summary", json={"post_id": 1, "provider": "x"}).status_code == 400
