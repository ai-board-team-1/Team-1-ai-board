"""MCP tool 테스트와 Agent 테스트가 함께 쓰는 픽스처."""
import pytest

import mcp_server
import rag


@pytest.fixture
def board_db(monkeypatch, tmp_path):
    test_db = mcp_server.db.client["mini_board_test"]
    monkeypatch.setattr(mcp_server, "db", test_db)
    monkeypatch.setattr(mcp_server, "LOG_PATH", tmp_path / "mcp.jsonl")
    test_db.posts.insert_many([
        {
            "_id": 1, "title": "첫 글", "body": "본문", "author": "student01", "tags": ["test"],
            "comments": [{"author": "b", "body": "댓글"}], "created_at": "2026-08-05T09:30:00",
        },
        {
            "_id": 2, "title": "둘째 글", "body": "다른 본문", "author": "student02",
            "tags": ["test", "운영체제"], "comments": [], "created_at": "2026-08-06T10:00:00",
        },
    ])
    yield test_db
    test_db.client.drop_database("mini_board_test")


@pytest.fixture
def fake_retrieve(monkeypatch):
    def retrieve(question, threshold=rag.THRESHOLD, n_chunks=rag.N_CHUNKS, k_posts=rag.K_POSTS):
        return [
            {"post_id": 1, "kind": "body", "seq": 0, "score": 0.5, "text": "첫 글"},
            {"post_id": 2, "kind": "body", "seq": 0, "score": 0.4, "text": "둘째 글"},
        ]

    monkeypatch.setattr(rag, "retrieve", retrieve)
