"""MCP tool 검증 스크립트 (mcp_tools.py)

실행:  python test_mcp_tools.py

- tool별 정상 입력 / 잘못된 입력 / 없는 게시글 / LLM 호출 실패(강제) 확인
- 성공·실패 응답 형식(success, error_code, error) 확인
- tool_logs 컬렉션에 호출 로그가 쌓이는지 확인
결과는 results/mcp_tools/ 에 JSON과 요약 markdown으로 저장된다.
"""
import os
import json
from datetime import datetime
from pathlib import Path

from database import posts_collection, tool_logs_collection
from mcp_tools import call_tool

OUT_DIR = Path(__file__).resolve().parent / "results" / "mcp_tools"
OUT_DIR.mkdir(parents=True, exist_ok=True)
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
lines = []


def log(text=""):
    print(text)
    lines.append(text)


def brief(result):
    if result.get("success"):
        keys = [k for k in ("count", "insufficient", "is_duplicate", "tags", "comment_count") if k in result]
        return "성공 " + ", ".join(f"{k}={result[k]}" for k in keys)
    return f"실패 [{result.get('error_code')}] {result.get('error')}"



def test_mcp_tools():
    log("## MCP tool 직접 호출\n")
    post = posts_collection.find_one({"comments.0": {"$exists": True}}) or posts_collection.find_one()
    pid = str(post["_id"])
    log(f"테스트용 게시글: {pid} / {post.get('title')}\n")

    cases = [
        # (설명, tool, 입력, 기대: True=성공 / 오류코드)
        ("rag_search 정상", "rag_search", {"question": "교착 상태가 발생하는 조건", "limit": 3}, True),
        ("rag_search 빈 질문", "rag_search", {"question": "   "}, "INVALID_INPUT"),
        ("rag_search limit 범위 밖", "rag_search", {"question": "RAG", "limit": 99}, "INVALID_INPUT"),
        ("search_posts 정상", "search_posts", {"keyword": "RAG", "limit": 3}, True),
        ("search_posts 너무 긴 검색어", "search_posts", {"keyword": "가" * 101}, "INVALID_INPUT"),
        ("get_post 정상", "get_post", {"post_id": pid}, True),
        ("get_post 잘못된 ID 형식", "get_post", {"post_id": "abc"}, "INVALID_INPUT"),
        ("get_post 없는 게시글", "get_post", {"post_id": "0" * 24}, "NOT_FOUND"),
        ("get_post 필수값 누락", "get_post", {}, "INVALID_INPUT"),
        ("get_post 알 수 없는 입력", "get_post", {"post_id": pid, "hack": 1}, "INVALID_INPUT"),
        ("summarize_thread 정상", "summarize_thread", {"post_id": pid}, True),
        ("summarize_thread 없는 게시글", "summarize_thread", {"post_id": "0" * 24}, "NOT_FOUND"),
        ("suggest_tags 정상", "suggest_tags", {"title": "청크 크기 질문", "content": "RAG에서 chunk 크기를 256 토큰으로 정한 이유가 궁금합니다."}, True),
        ("suggest_tags 빈 본문", "suggest_tags", {"content": ""}, "INVALID_INPUT"),
        ("detect_duplicate 정상(기존 글 그대로)", "detect_duplicate", {"title": post["title"], "body": post["body"]}, True),
        ("detect_duplicate 너무 긴 본문", "detect_duplicate", {"title": "t", "body": "가" * 5001}, "INVALID_INPUT"),
        ("없는 tool", "delete_all_posts", {}, "UNKNOWN_TOOL"),
    ]

    before = tool_logs_collection.count_documents({})
    rows, passed = [], 0
    log("| 케이스 | 기대 | 결과 | 판정 |")
    log("|---|---|---|---|")
    for desc, name, args, expect in cases:
        result = call_tool(name, args)
        ok = result.get("success") is True if expect is True else result.get("error_code") == expect
        passed += ok
        rows.append({"case": desc, "tool": name, "input": args, "expect": expect, "result": result, "pass": ok})
        log(f"| {desc} | {'성공' if expect is True else expect} | {brief(result)} | {'✅' if ok else '❌'} |")

    # LLM 호출 실패 강제
    os.environ["FORCE_LLM_ERROR"] = "1"
    result = call_tool("summarize_thread", {"post_id": pid})
    del os.environ["FORCE_LLM_ERROR"]
    ok = result.get("error_code") == "LLM_ERROR"
    passed += ok
    rows.append({"case": "LLM 호출 실패(강제)", "tool": "summarize_thread", "result": result, "pass": ok})
    log(f"| LLM 호출 실패(강제) | LLM_ERROR | {brief(result)} | {'✅' if ok else '❌'} |")

    after = tool_logs_collection.count_documents({})
    total = len(cases) + 1
    log(f"\n통과: {passed}/{total}")
    log(f"tool_logs 증가: {after - before}건 (호출 {total}건)")
    recent = list(tool_logs_collection.find({}, {"_id": 0, "tool_name": 1, "status": 1, "error_code": 1,
                                                  "processing_time_ms": 1, "created_at": 1})
                  .sort("created_at", -1).limit(5))
    log("최근 로그 5건:")
    for r in recent:
        log(f"  - {r['tool_name']} {r['status']} {r.get('error_code') or ''} {r.get('processing_time_ms')}ms")
    return rows



if __name__ == "__main__":
    rows = test_mcp_tools()
    (OUT_DIR / f"run_{STAMP}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (OUT_DIR / f"summary_{STAMP}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n저장: results/mcp_tools/run_{STAMP}.json, summary_{STAMP}.md")
