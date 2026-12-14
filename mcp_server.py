"""게시판 tool을 MCP로 제공한다. 로그는 logs/mcp.jsonl에 한 줄씩 남긴다."""
import json
import re
import time
from collections import Counter
from datetime import date, datetime
from functools import wraps
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import rag
from db import db

board = MCPServer("board")
LOG_PATH = Path(__file__).parent / "logs" / "mcp.jsonl"


def logged(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        error = None
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            error = str(e)
            raise
        finally:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            row = {
                "time": datetime.now().isoformat(timespec="seconds"),
                "tool": fn.__name__,
                "args": kwargs,
                "ok": error is None,
                "ms": round((time.perf_counter() - start) * 1000, 2),
            }
            if error:
                row["error"] = error
            with LOG_PATH.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    return wrapper


def check_date(name, value):
    """YYYY-MM-DD만 받는다. date.fromisoformat은 '20261214'도 통과시켜 문자열 비교가 틀어진다."""
    try:
        ok = date.fromisoformat(value).isoformat() == value
    except ValueError:
        ok = False
    if not ok:
        raise ToolError(f"{name}은 YYYY-MM-DD 형식이어야 합니다. 지금 값: {value}")


@board.tool()
@logged
def search_posts(
    query: str = "", tag: str = "", date_from: str = "", date_to: str = "", limit: int = 5
) -> dict[str, Any]:
    """제목·본문·댓글에서 낱말을 찾거나 태그·작성일로 거른다. 결과가 없으면 count가 0이다."""
    query, tag, date_from, date_to = query.strip(), tag.strip(), date_from.strip(), date_to.strip()
    if not (query or tag or date_from or date_to):
        raise ToolError("검색 조건이 없습니다. query, tag, date_from, date_to 중 하나를 넣으세요.")
    if not 1 <= limit <= 20:
        raise ToolError(f"limit은 1~20 사이여야 합니다. 지금 값: {limit}")
    if date_from:
        check_date("date_from", date_from)
    if date_to:
        check_date("date_to", date_to)
    if date_from and date_to and date_from > date_to:
        raise ToolError("date_from이 date_to보다 늦습니다. 두 날짜 순서를 바꾸세요.")

    cond = {}
    if query:
        pattern = {"$regex": re.escape(query), "$options": "i"}
        cond["$or"] = [{"title": pattern}, {"body": pattern}, {"comments.body": pattern}]
    if tag:
        cond["tags"] = tag
    if date_from or date_to:
        cond["created_at"] = {}
        if date_from:
            cond["created_at"]["$gte"] = date_from
        if date_to:
            cond["created_at"]["$lte"] = date_to + "T23:59:59"
    posts = db.posts.find(cond, {"title": 1, "tags": 1, "created_at": 1}).sort("created_at", -1).limit(limit)
    rows = [
        {"id": p["_id"], "title": p["title"], "tags": p["tags"], "created_at": p["created_at"]}
        for p in posts
    ]
    return {"count": len(rows), "posts": rows}


@board.tool()
@logged
def get_post(post_id: int) -> dict[str, Any]:
    """게시글 하나를 댓글까지 돌려준다."""
    if post_id < 1:
        raise ToolError(f"post_id는 1 이상이어야 합니다. 지금 값: {post_id}")
    post = db.posts.find_one({"_id": post_id})
    if post is None:
        raise ToolError(f"{post_id}번 게시글이 없습니다. search_posts로 먼저 ID를 찾으세요.")
    post["id"] = post.pop("_id")
    return post


@board.tool()
@logged
def suggest_tags(title: str, body: str) -> dict[str, Any]:
    """비슷한 글들이 실제로 쓴 태그에서 많은 순으로 3개를 고른다."""
    if not title.strip() and not body.strip():
        raise ToolError("title과 body가 모두 비었습니다. 태그를 추천할 글 내용을 넣으세요.")
    hits = rag.retrieve(title + "\n" + body, threshold=0)
    ids = list(dict.fromkeys(h["post_id"] for h in hits))
    tags = Counter(t for p in db.posts.find({"_id": {"$in": ids}}, {"tags": 1}) for t in p["tags"])
    return {"tags": [t for t, _ in tags.most_common(3)]}


@board.tool()
@logged
def detect_duplicate(title: str, body: str, limit: int = 3) -> dict[str, Any]:
    """새 글과 비슷한 기존 글 후보를 돌려준다. 중복인지 판단하지는 않는다."""
    if not title.strip() and not body.strip():
        raise ToolError("title과 body가 모두 비었습니다. 비교할 글 내용을 넣으세요.")
    if not 1 <= limit <= 10:
        raise ToolError(f"limit은 1~10 사이여야 합니다. 지금 값: {limit}")
    hits = rag.retrieve(title + "\n" + body, threshold=0, k_posts=limit)
    scores = {}
    for h in hits:
        scores[h["post_id"]] = max(scores.get(h["post_id"], 0), h["score"])
    titles = {p["_id"]: p["title"] for p in db.posts.find({"_id": {"$in": list(scores)}}, {"title": 1})}
    candidates = [{"id": i, "title": titles[i], "score": round(s, 3)} for i, s in scores.items()]
    return {"candidates": candidates}


if __name__ == "__main__":
    board.run()
