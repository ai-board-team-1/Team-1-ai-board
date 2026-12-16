"""실제로 쌓인 실행 기록(agent_runs, tool_logs) 전체를 훑어보는 읽기 전용 점검 스크립트.

회귀 테스트는 미리 만든 질문만 검사한다. 이 스크립트는 지금까지 실제로 돌아간
모든 실행을 대상으로 "어디서 느리고, 어디서 실패하고, 어떤 실행이 의심스러운지" 본다.
DB에는 아무것도 쓰지 않는다.

    python audit_runs.py
"""
from collections import Counter
from statistics import median

from database import agent_runs_collection, tool_logs_collection
from run_checks import suspicious_reasons


def _pct(values, p):
    if not values:
        return 0
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * p))]


runs = list(agent_runs_collection.find({}, {"steps": 0, "metrics": 0}))
print(f"실행 기록: {len(runs)}건\n")

print("[유형별]", dict(Counter(r.get("intent") or "(없음)" for r in runs)))
print("[종료 이유]", dict(Counter(r.get("stopped_by") or "(없음/실행 중 멈춤)" for r in runs)))

times = [r["elapsed_ms"] for r in runs if isinstance(r.get("elapsed_ms"), (int, float))]
if times:
    print(f"[처리 시간] 중앙값 {median(times)/1000:.1f}초 · 상위10% {_pct(times, 0.9)/1000:.1f}초 · 최대 {max(times)/1000:.1f}초")

fail_codes = Counter(f.get("error_code") or "(코드 없음)"
                     for r in runs for f in (r.get("failures") or []) if isinstance(f, dict))
print("[Agent 실행 중 tool 실패]", dict(fail_codes) or "없음")

logs = list(tool_logs_collection.find({}, {"tool_name": 1, "status": 1, "error_code": 1, "error": 1, "run_id": 1}))
errs = [l for l in logs if l.get("status") == "error"]
# run_id가 없으면 Agent 루프를 거치지 않은 호출이다 (직접 테스트/스크립트에서 부른 것).
# 실제 서비스 실패와 섞이면 헷갈리니 따로 센다.
real_errs = [l for l in errs if l.get("run_id")]
test_errs = [l for l in errs if not l.get("run_id")]
print(f"\n[tool_logs] 전체 {len(logs)}건 · 실패 {len(errs)}건 "
      f"(실제 Agent 실행 {len(real_errs)}건 · run_id 없음=테스트/직접 호출 추정 {len(test_errs)}건)")

print("  -- 실제 Agent 실행에서 난 실패 --")
for (tool, code), n in Counter(
    (l.get("tool_name") or "(이름 없음)", l.get("error_code") or "(코드 없음)") for l in real_errs
).most_common(10):
    print(f"   {tool:18} {code:16} {n}건")

if test_errs:
    print("  -- run_id 없음: 테스트/직접 호출로 추정, 실제 서비스 실패 아님 --")
    for (tool, code), n in Counter(
        (l.get("tool_name") or "(이름 없음)", l.get("error_code") or "(코드 없음)") for l in test_errs
    ).most_common(10):
        print(f"   {tool:18} {code:16} {n}건")

print("\n[의심스러운 실행] (오류는 없지만 다시 볼 만한 것, run_checks.py 규칙)")
by_reason = {}
for r in runs:
    for reason in suspicious_reasons(r):
        by_reason.setdefault(reason, []).append(r)
if not by_reason:
    print(" - 없음")
for reason, hits in sorted(by_reason.items(), key=lambda kv: -len(kv[1])):
    print(f" - {reason}: {len(hits)}건")
    for r in hits[:3]:
        print(f"     /runs/{r['_id']}  {(r.get('request') or '')[:40]!r}")
