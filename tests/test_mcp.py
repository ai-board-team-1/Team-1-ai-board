import asyncio
import json

from mcp import Client

import mcp_server

# board_db, fake_retrieve 픽스처는 conftest.py에 있다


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
