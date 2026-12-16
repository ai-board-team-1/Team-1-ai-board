"""관측 리포트: agent_runs에서 최근 실행 지표를 집계한다.

실행:  python ops_report.py            # 최근 24시간
       python ops_report.py --hours 3  # 최근 3시간
       python ops_report.py --json     # 기계가 읽을 JSON

보는 것: 실행 수, 성공/오류, 종료 이유, 실패율, 응답 시간 p50/p95, LLM 호출·재시도·토큰·추정 비용, 오류 코드 순위
"""
import argparse
import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from database import agent_runs_collection


def percentile(values, pct):
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * pct / 100
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 1)


def build_report(hours):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    runs = list(agent_runs_collection.find(
        {"started_at": {"$gte": since}},
        {"status": 1, "intent": 1, "stopped_by": 1, "failures": 1, "elapsed_ms": 1, "metrics": 1},
    ))
    elapsed = [r["elapsed_ms"] for r in runs if isinstance(r.get("elapsed_ms"), (int, float))]
    metrics = [r.get("metrics") or {} for r in runs]
    with_failures = [r for r in runs if r.get("failures")]
    codes = Counter(f.get("error_code") for r in runs for f in (r.get("failures") or []))
    total = len(runs)
    return {
        "window_hours": hours,
        "runs": total,
        "status": dict(Counter(r.get("status") for r in runs)),
        "intent": dict(Counter(r.get("intent") for r in runs)),
        "stopped_by": dict(Counter(r.get("stopped_by") for r in runs)),
        "failure_rate": round(len(with_failures) / total, 3) if total else None,
        "latency_ms": {"p50": percentile(elapsed, 50), "p95": percentile(elapsed, 95),
                       "max": max(elapsed) if elapsed else None},
        "llm": {
            "calls": sum(m.get("llm_calls", 0) for m in metrics),
            "retries": sum(m.get("llm_retries", 0) for m in metrics),
            "errors": sum(m.get("llm_errors", 0) for m in metrics),
            "tokens_total": sum(m.get("tokens_total", 0) for m in metrics),
            "est_cost_usd": round(sum(m.get("est_cost_usd", 0) for m in metrics), 4),
            "runs_with_metrics": sum(1 for m in metrics if m),
        },
        "top_error_codes": codes.most_common(5),
    }


def to_markdown(r):
    lat, llm = r["latency_ms"], r["llm"]
    rate = "-" if r["failure_rate"] is None else f"{r['failure_rate'] * 100:.1f}%"
    lines = [
        f"## Agent 운영 리포트 (최근 {r['window_hours']}시간)",
        f"- 실행 수: {r['runs']}  /  상태: {r['status']}",
        f"- 실패가 1개 이상 있었던 실행 비율: {rate}",
        f"- 응답 시간: p50 {lat['p50']}ms · p95 {lat['p95']}ms · 최대 {lat['max']}ms",
        f"- 종료 이유: {r['stopped_by']}",
        f"- 요청 유형: {r['intent']}",
        f"- LLM: 호출 {llm['calls']} · 재시도 {llm['retries']} · 오류 {llm['errors']} · "
        f"토큰 {llm['tokens_total']:,} · 추정 비용 ${llm['est_cost_usd']}"
        f"  (지표가 있는 실행 {llm['runs_with_metrics']}건 기준)",
        f"- 많이 난 오류 코드: {r['top_error_codes'] or '없음'}",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    report = build_report(args.hours)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str) if args.json else to_markdown(report))
