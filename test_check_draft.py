"""9단계 "AI로 점검" 실제 실행 확인 (Gemini + Atlas 사용)

실행:  python test_check_draft.py
시연용 초안 3개로 check_draft를 돌려 완료 기준을 확인하고 results/check_draft/에 저장한다.
  A) 기존 글을 다른 말로 쓴 초안  -> 중복 가능성 중간 이상 + 관련 글
  B) 기존 글을 그대로 복사한 초안 -> 중복 가능성 높음 + 기존 글 댓글 제안 (시연 대비책)
  C) 게시판에 없는 주제의 초안    -> 새 글 작성 제안
"""
import json
import os
import time
from datetime import datetime
from pathlib import Path

import agent

DRAFTS = [
    ("A_비슷한_초안", {"medium", "high"}, None,
     "청크 크기를 얼마로 잡아야 RAG 검색이 잘 되나요?",
     "문서를 chunk로 나눠서 embedding을 만들고 있는데, chunk size를 너무 크게 하거나 작게 하면 검색 품질이 "
     "어떻게 달라지는지 궁금합니다. 적당한 크기를 정하는 기준이 있을까요?", ["RAG"]),
    ("B_복사한_초안", {"high"}, "comment_existing",
     "RAG에서 chunk size는 어떻게 정하나요?",
     "긴 문서를 일정한 크기의 chunk로 분할한 뒤 embedding을 생성하려고 합니다. chunk size가 너무 크거나 작을 때 "
     "검색 품질에 어떤 영향이 있는지 궁금합니다.", []),
    ("C_새로운_초안", {"low", "medium"}, "new_post",
     "웹소켓 질문",
     "브라우저와 서버를 WebSocket으로 연결했는데 아무 메시지도 없으면 30초쯤 뒤에 연결이 끊깁니다. "
     "heartbeat(ping/pong)를 보내야 한다고 들었는데 간격은 어떻게 정하는 게 좋을까요?", ["WebSocket"]),
]
REQUIRED = ["duplicate", "related_posts", "suggestion", "improved_titles", "suggested_tags", "used_tools"]
PAUSE_SEC = int(os.getenv("AGENT_TEST_PAUSE", "8"))

if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "results" / "check_draft"
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    rows, lines = [], [f"# AI로 점검 실행 결과 {datetime.now():%Y-%m-%d %H:%M}", ""]
    for i, (name, want_likelihood, want_suggestion, title, body, tags) in enumerate(DRAFTS):
        if i:
            time.sleep(PAUSE_SEC)
        t0 = time.perf_counter()
        r = agent.check_draft(title, body, tags)
        sec = time.perf_counter() - t0
        checks = {
            "6개 항목": all(k in r for k in REQUIRED) and bool(r["improved_titles"]),
            "중복 가능성": r["duplicate"]["likelihood"] in want_likelihood,
            "제안": want_suggestion is None or r["suggestion"]["type"] == want_suggestion,
            "관련 글(중복 초안)": name == "C_새로운_초안" or bool(r["related_posts"]),
        }
        ok = all(checks.values())
        rows.append({"draft": name, "pass": ok, "checks": checks, "seconds": round(sec, 1), "result": r})
        lines += [f"## {name} {'✅' if ok else '❌'} ({sec:.1f}초)",
                  f"- 중복 가능성: {r['duplicate']['label']} — {r['duplicate']['reason']}",
                  f"- 관련 게시글: " + (", ".join(f"[{p['post_id']}] {p['title']}" for p in r["related_posts"]) or "없음"),
                  f"- 제안: {r['suggestion']['label']} — {r['suggestion']['reason']}",
                  f"- 개선된 제목: {r['improved_titles']}",
                  f"- 추천 태그: {r['suggested_tags']}",
                  f"- 사용한 tool: {' → '.join(r['used_tools'])}",
                  f"- AI 판단 사용: {r['ai_judgment']} / 실패: {r['failures'] or '없음'}",
                  f"- 확인: {checks}", ""]
        print("\n".join(lines[-10:]))
    (out / f"run_{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (out / f"summary_{stamp}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"저장: results/check_draft/run_{stamp}.json, summary_{stamp}.md")
    if agent.get_client:
        agent.get_client().flush()
