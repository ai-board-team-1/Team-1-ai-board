"""Agent 검증 스크립트 (agent.py · POST /api/agent/run 내부 로직)

실행:  python test_agent.py

- 요청 유형 4개(qa, duplicate, writing, comment_summary) + 분류 불가 요청 처리 확인
- 모든 실행에서 RAG/MCP tool이 1회 이상 호출되는지 확인
- 안전장치: 같은 tool 반복 방지, 최대 반복 횟수, tool 실패 이유 표시
- agent_runs 컬렉션에 실행 로그가 쌓이는지 확인
결과는 results/agent/ 에 JSON과 요약 markdown으로 저장된다.
"""
import os
import json
import time
from datetime import datetime
from pathlib import Path

from database import posts_collection, agent_runs_collection
import agent

OUT_DIR = Path(__file__).resolve().parent / "results" / "agent"
OUT_DIR.mkdir(parents=True, exist_ok=True)
STAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
PAUSE_SEC = int(os.getenv("AGENT_TEST_PAUSE", "8"))
lines = []


def log(text=""):
    print(text)
    lines.append(text)



def test_agent():
    log("## Agent\n")
    post = posts_collection.find_one({"comments.1": {"$exists": True}}) or posts_collection.find_one()
    pid = str(post["_id"])
    requests = [
        ("qa", "교착 상태가 생기려면 어떤 조건이 필요해?"),  # seed-017 근거
        ("qa", "로그인 정보를 브라우저에 두는 방식이랑 서버에 두는 방식은 뭐가 달라?"),  # 단어는 다르지만 seed-022 쿠키/세션 (의미 검색 확인)
        ("duplicate", f"이 글 올려도 될까? 중복인지 확인해줘. 제목: {post['title']} 본문: {post['body'][:300]}"),
        ("writing", "제목: 질문있어요 / 본문: Flask에서 MongoDB 연결이 자꾸 끊기는데 원인이 뭘까요? 제목이랑 태그 추천해줘"),
        ("comment_summary", f"{pid} 게시글 댓글 요약해줘"),
        ("unknown", "오늘 저녁 메뉴 추천해줘"),
    ]
    rows = []
    for i, (expect, text) in enumerate(requests):
        if i:
            time.sleep(PAUSE_SEC)  # 무료 티어 분당 호출 한도 대비
        r = agent.run_agent(text)
        ok_intent = r["intent"] == expect
        ok_tool = expect == "unknown" or len(r["used_tools"]) >= 1
        rows.append({"expect": expect, "request": text, "result": r, "pass": ok_intent and ok_tool})
        log(f"### [{expect}] {text[:60]}")
        log(f"- 분류: {r['intent']} ({r['classify_method']}) {'✅' if ok_intent else '❌'}")
        log(f"- 사용 tool: {r['used_tools']} / 반복 {r['iterations']}회 / 종료 {r['stopped_by']}")
        for s in r["steps"]:
            log(f"  - step{s['step']} {s['tool']} {json.dumps(s['input'], ensure_ascii=False)[:80]} -> {s['result_summary'][:100]}")
        log(f"- 답변:\n```\n{r['answer']}\n```\n")

    log("### 안전장치 확인")
    # (1) 같은 tool + 같은 입력 반복 차단
    seen = set()
    first, _ = agent.execute_tool_call("rag_search", {"question": "RAG"}, ["rag_search"], seen)
    second, executed = agent.execute_tool_call("rag_search", {"question": "RAG"}, ["rag_search"], seen)
    ok_dup = second.get("error_code") == "DUPLICATE_CALL" and not executed
    log(f"- 같은 tool 반복 방지: 두 번째 호출 -> {second.get('error_code')} {'✅' if ok_dup else '❌'}")

    # (2) 최대 반복 횟수 (1회로 줄여 실행)
    r = agent.run_agent("RAG에서 chunk size를 정하는 기준을 관련 글 원문까지 확인해서 자세히 알려줘", max_steps=1)
    ok_max = r["iterations"] == 1 and r["stopped_by"] in ("max_steps", "answered")
    log(f"- 최대 반복(max_steps=1): iterations={r['iterations']}, stopped_by={r['stopped_by']} {'✅' if ok_max else '❌'}")

    # (3) tool 일부러 실패 -> 최종 답변에 실패 이유
    os.environ["FORCE_LLM_ERROR"] = "1"
    r = agent.run_agent(f"{pid} 게시글 댓글 요약해줘")
    del os.environ["FORCE_LLM_ERROR"]
    ok_fail = "실패한 tool" in r["answer"]
    log(f"- tool 강제 실패: failures={r['failures']} {'✅' if ok_fail else '❌'}")
    log(f"```\n{r['answer']}\n```")

    log(f"\nagent_runs 저장 건수(전체): {agent_runs_collection.count_documents({})}")
    rows.append({"safety": {"duplicate_block": ok_dup, "max_steps": ok_max, "failure_reason": ok_fail}})
    return rows

if __name__ == "__main__":
    rows = test_agent()
    (OUT_DIR / f"run_{STAMP}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (OUT_DIR / f"summary_{STAMP}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\n저장: results/agent/run_{STAMP}.json, summary_{STAMP}.md")
    # 짧게 끝나는 스크립트라 Langfuse로 남은 기록을 다 보낸 뒤 종료한다.
    if agent.get_client:
        agent.get_client().flush()
