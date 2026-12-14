import asyncio
import json

import pytest
from mcp import Client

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


def run(calls):
    """메모리 연결 Client(board)로 tool을 차례로 부른다."""

    async def go():
        async with Client(mcp_server.board) as client:
            return [await client.call_tool(name, arguments) for name, arguments in calls]

    return asyncio.run(go())


def tool_names():
    async def go():
        async with Client(mcp_server.board) as client:
            return [t.name for t in (await client.list_tools()).tools]

    return asyncio.run(go())


def test_tool_list():
    assert {"search_posts", "get_post", "suggest_tags", "detect_duplicate"} <= set(tool_names())


def test_get_post(board_db):
    res = run([("get_post", {"post_id": 1})])[0]
    assert res.is_error is False
    assert res.structured_content["id"] == 1
    assert res.structured_content["title"] == "첫 글"
    assert res.structured_content["comments"][0]["body"] == "댓글"


def test_get_post_missing(board_db):
    res = run([("get_post", {"post_id": 999})])[0]
    assert res.is_error is True
    assert "999" in res.content[0].text


def test_get_post_out_of_range(board_db):
    assert run([("get_post", {"post_id": 0})])[0].is_error is True


def test_search_posts_limit_out_of_range(board_db):
    assert run([("search_posts", {"query": "a", "limit": 0})])[0].is_error is True


def test_search_posts_rejects_empty_or_bad_dates(board_db):
    results = run([
        ("search_posts", {}),
        ("search_posts", {"query": "   "}),
        ("search_posts", {"date_from": "20261214"}),
        ("search_posts", {"date_from": "2026-12-10", "date_to": "2026-12-01"}),
    ])
    assert all(res.is_error for res in results)


def test_search_posts_zero_results(board_db):
    res = run([("search_posts", {"query": "없는낱말"})])[0]
    assert res.is_error is False
    assert json.loads(res.content[0].text)["count"] == 0


def test_suggest_tags(board_db, fake_retrieve):
    res = run([("suggest_tags", {"title": "스레드", "body": "문맥 교환"})])[0]
    assert res.is_error is False
    assert res.structured_content == {"tags": ["test", "운영체제"]}


def test_suggest_tags_empty(board_db, fake_retrieve):
    assert run([("suggest_tags", {"title": " ", "body": ""})])[0].is_error is True


def test_detect_duplicate(board_db, fake_retrieve):
    res = run([("detect_duplicate", {"title": "t", "body": "b"})])[0]
    assert res.is_error is False
    assert res.structured_content == {
        "candidates": [
            {"id": 1, "title": "첫 글", "score": 0.5},
            {"id": 2, "title": "둘째 글", "score": 0.4},
        ]
    }


def test_detect_duplicate_validation(board_db, fake_retrieve):
    results = run([
        ("detect_duplicate", {"title": "", "body": ""}),
        ("detect_duplicate", {"title": "t", "body": "b", "limit": 0}),
        ("detect_duplicate", {"title": "t", "body": "b", "limit": 11}),
    ])
    assert all(res.is_error for res in results)


def test_logs_each_call(board_db):
    run([("get_post", {"post_id": 1}), ("get_post", {"post_id": 999})])
    rows = [json.loads(line) for line in mcp_server.LOG_PATH.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2
    assert rows[0]["tool"] == "get_post" and rows[0]["ok"] is True
    assert rows[1]["ok"] is False and "999" in rows[1]["error"]
