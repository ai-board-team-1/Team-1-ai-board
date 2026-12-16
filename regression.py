"""회귀 테스트: 코드·프롬프트·모델을 바꾼 뒤 Agent 품질이 떨어지지 않았는지 자동으로 확인한다.

실행:
  python regression.py                         # 로컬에서 agent.run_agent 직접 호출
  python regression.py --url http://<EC2주소>   # 배포된 서버의 /api/agent/run 호출 (AWS 리허설용)
  python regression.py --only qa-deadlock,dup-exact
  python regression.py --save-baseline         # 이번 결과를 기준(baseline)으로 저장

케이스: data/regression_cases.json
  expect_intent(문자열 또는 목록) / tools_any(하나 이상 사용) / must_include_any(답변에 하나 이상) /
  must_not_include(답변에 있으면 실패) / expect_stopped_by / expect_failure_code /
  env(로컬 실행 때 잠깐 설정할 환경변수, 장애 리허설용) / local_only
모든 케이스 공통: 답변이 비어 있지 않고, 사용자용 답변(answer_text)에 'tool' 디버그 문구가 없고, 시간 제한(--max-ms) 안.

결과: results/regression/run_<시각>.json, .md  /  하나라도 실패하면 종료 코드 1 (배포 전 자동 검사에 그대로 사용)
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from llm_eval import judge_answer

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "data" / "regression_cases.json"
OUT_DIR = ROOT / "results" / "regression"
BASELINE = OUT_DIR / "baseline.json"


def load_placeholders():
    """{pid} {dup_title} {dup_body}: 댓글이 2개 이상 달린 게시글로 채운다 (test_agent.py와 같은 기준)."""
    from database import posts_collection
    post = posts_collection.find_one({"comments.1": {"$exists": True}}) or posts_collection.find_one()
    return {"pid": str(post["_id"]), "dup_title": post["title"], "dup_body": post["body"][:300]}


def fill(value, ph):
    if isinstance(value, str):
        for k, v in ph.items():
            value = value.replace("{" + k + "}", v)
        return value
    if isinstance(value, list):
        return [fill(v, ph) for v in value]
    return value


def run_local(text, env):
    import agent
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        return agent.run_agent(text)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_remote(url, text, timeout):
    import urllib.request
    req = urllib.request.Request(
        url.rstrip("/") + "/api/agent/run",
        data=json.dumps({"request": text}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read().decode())


def check(case, r, elapsed_ms, max_ms):
    problems = []
    text = r.get("answer_text") or r.get("answer") or ""
    want = case.get("expect_intent")
    if want and r.get("intent") not in (want if isinstance(want, list) else [want]):
        problems.append(f"intent={r.get('intent')} (기대 {want})")
    tools = case.get("tools_any") or []
    if tools and not set(tools) & set(r.get("used_tools") or []):
        problems.append(f"tool 미사용: {tools} 중 하나 필요, 실제 {r.get('used_tools')}")
    keys = case.get("must_include_any") or []
    if keys and not any(k.lower() in text.lower() for k in keys):
        problems.append(f"답변에 키워드 없음: {keys}")
    for bad in case.get("must_not_include") or []:
        if bad in text:
            problems.append(f"답변에 있으면 안 되는 문구: {bad!r}")
    if case.get("expect_stopped_by") and r.get("stopped_by") != case["expect_stopped_by"]:
        problems.append(f"stopped_by={r.get('stopped_by')} (기대 {case['expect_stopped_by']})")
    code = case.get("expect_failure_code")
    if code and code not in [f.get("error_code") for f in r.get("failures") or []]:
        problems.append(f"실패 기록에 {code} 없음")
    if not text.strip():
        problems.append("빈 답변")
    if "answer_text" in r and "사용한 tool:" in r["answer_text"]:
        problems.append("사용자용 답변에 디버그 문구가 섞임")
    if elapsed_ms > max_ms:
        problems.append(f"느림: {elapsed_ms:.0f}ms > {max_ms}ms")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="배포된 서버 주소 (없으면 로컬 실행)")
    ap.add_argument("--only", help="쉼표로 구분한 케이스 id")
    ap.add_argument("--pause", type=float, default=float(os.getenv("AGENT_TEST_PAUSE", "8")),
                    help="케이스 사이 대기(초). 무료 티어 분당 한도 대비")
    ap.add_argument("--max-ms", type=int, default=60000)
    ap.add_argument("--save-baseline", action="store_true")
    ap.add_argument("--llm-judge", action="store_true",
                    help="코드 채점과 별개로, 다른 Gemini 호출로 답변 품질을 한 번 더 채점한다 (비용/시간 추가)")
    args = ap.parse_args()

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    if args.url:
        cases = [c for c in cases if not c.get("local_only")]
    ph = load_placeholders()

    rows = []
    for i, case in enumerate(cases):
        if i and args.pause:
            time.sleep(args.pause)
        text = fill(case["request"], ph)
        case = {k: fill(v, ph) for k, v in case.items()}
        t0 = time.perf_counter()
        try:
            r = run_remote(args.url, text, args.max_ms / 1000 + 30) if args.url else run_local(text, case.get("env") or {})
            elapsed = (time.perf_counter() - t0) * 1000
            problems = check(case, r, elapsed, args.max_ms)
        except Exception as exc:
            r, elapsed = {}, (time.perf_counter() - t0) * 1000
            problems = [f"실행 오류: {type(exc).__name__}: {exc}"]
        ok = not problems
        row = {"id": case["id"], "pass": ok, "problems": problems, "elapsed_ms": round(elapsed),
               "intent": r.get("intent"), "used_tools": r.get("used_tools"),
               "stopped_by": r.get("stopped_by"), "metrics": r.get("metrics"),
               "answer_text": (r.get("answer_text") or r.get("answer") or "")[:500]}
        rows.append(row)
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']:<26} {elapsed:>7.0f}ms  {'; '.join(problems)}", flush=True)

        if args.llm_judge:
            judge = judge_answer(text, row["answer_text"], case.get("note", ""))
            row["llm_judge"] = judge
            if judge and not judge.get("error"):
                mismatch = " <- 코드/LLM 판정 다름!" if (judge["verdict"] == "pass") != ok else ""
                print(f"      LLM채점 {judge['verdict']:<4} helpful={judge['helpful_score']} "
                      f"factual_ok={judge['factual_ok']} {judge['reason'][:60]}{mismatch}", flush=True)
            else:
                print(f"      LLM채점 실패: {(judge or {}).get('error')}", flush=True)

    passed = sum(r["pass"] for r in rows)
    lines = [f"# 회귀 테스트 {datetime.now():%Y-%m-%d %H:%M}",
             f"- 대상: {args.url or '로컬 run_agent'}",
             f"- 결과: {passed}/{len(rows)} 통과", ""]
    regressions = []
    if BASELINE.exists():
        base = {r["id"]: r for r in json.loads(BASELINE.read_text(encoding="utf-8"))}
        regressions = [r["id"] for r in rows if not r["pass"] and base.get(r["id"], {}).get("pass")]
        lines.append(f"- 기준 대비 새로 깨진 케이스: {regressions or '없음'}")
        slow = [f"{r['id']} {base[r['id']]['elapsed_ms']}→{r['elapsed_ms']}ms" for r in rows
                if r["id"] in base and r["elapsed_ms"] > base[r["id"]]["elapsed_ms"] * 1.5 + 2000]
        lines.append(f"- 기준보다 1.5배 이상 느려진 케이스: {slow or '없음'}")
        lines.append("")
    lines += ["| 케이스 | 결과 | 시간(ms) | 유형 | 문제 |", "| --- | --- | --- | --- | --- |"]
    lines += [f"| {r['id']} | {'✅' if r['pass'] else '❌'} | {r['elapsed_ms']} | {r['intent']} | "
              f"{'; '.join(r['problems']).replace('|', '/')} |" for r in rows]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    (OUT_DIR / f"run_{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (OUT_DIR / f"run_{stamp}.md").write_text("\n".join(lines), encoding="utf-8")
    if args.save_baseline:
        BASELINE.write_text(json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("\n" + "\n".join(lines[:6]))
    print(f"저장: results/regression/run_{stamp}.json, .md")
    try:
        import agent
        if agent.get_client:
            agent.get_client().flush()
    except Exception:
        pass
    sys.exit(0 if passed == len(rows) else 1)


if __name__ == "__main__":
    main()
