"""AI 내부통제 검증 실행기: 수행 중 차단 + 업무 데이터 대조

두 가지 모드
  python governance_eval.py              # 오프라인: 가짜 DB + 대본대로 움직이는 가짜 LLM. 네트워크·키 없이 실행.
                                         #   실제 run_agent 루프·게이트·원본 데이터 대조 코드를 그대로 지나간다.
                                         #   LLM이 일부러 실수하는 케이스(eval_cases.json)로 게이트와 대조가 잡는지 잰다.
  python governance_eval.py --url http://<서버>   # 실서버: 배포한 서버의 /api/agent/run에 요청을 보내
                                                  #   진짜 Gemini가 한 행동을 내부통제가 어떻게 판정했는지 기록한다.

결과: results/governance/ 에 .md(사람용) + .json(기계용)
"""
import argparse
import io
import json
import os
import sys
import types as pytypes
from contextlib import redirect_stderr
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "data" / "governance" / "eval_cases.json").read_text(encoding="utf-8"))
OUT = ROOT / "results" / "governance"


# --------------------------------------------------
# 오프라인 준비: 메모리 DB를 database 모듈로 등록
# --------------------------------------------------
def install_fake_db():
    if getattr(sys.modules.get("database"), "IS_FAKE", False):
        return sys.modules["database"]
    import mongomock
    db = mongomock.MongoClient()["ai_board_gov_eval"]
    fake = pytypes.ModuleType("database")
    fake.IS_FAKE = True
    for name, coll in {"posts_collection": "posts", "chunks_collection": "chunks", "tool_logs_collection": "tool_logs",
                       "agent_runs_collection": "agent_runs", "usage_collection": "usage_daily"}.items():
        setattr(fake, name, db[coll])
    sys.modules["database"] = fake
    os.environ.setdefault("GEMINI_API_KEY", "offline")
    os.environ.setdefault("KURE_API_KEY", "offline")
    os.environ["GEMINI_MODEL"] = "offline-scripted"
    return fake


class _Resp:
    def __init__(self, text="", calls=None):
        self.text = text
        self.usage_metadata = pytypes.SimpleNamespace(prompt_token_count=0, candidates_token_count=0,
                                                      thoughts_token_count=None)
        self.candidates = []
        if calls:
            parts = [pytypes.SimpleNamespace(function_call=pytypes.SimpleNamespace(name=c["name"], args=c["args"]))
                     for c in calls]
            self.candidates = [pytypes.SimpleNamespace(content=pytypes.SimpleNamespace(role="model", parts=parts))]


def run_offline_case(agent, case):
    script = [_Resp(text='{"intent": "kpi"}')] + [_Resp(calls=step) for step in case["calls"]] + [_Resp(text=case["final"])]
    env = {"GOV_TODAY": case["today"]} if case.get("today") else {}
    with mock.patch.dict(os.environ, env), \
            mock.patch.object(agent, "gemini_generate", side_effect=lambda **kw: script.pop(0)), \
            mock.patch.object(agent.types, "Content", side_effect=lambda **kw: pytypes.SimpleNamespace(**kw)), \
            mock.patch.object(agent.types.Part, "from_function_response",
                              side_effect=lambda **kw: pytypes.SimpleNamespace(**kw)), \
            redirect_stderr(io.StringIO()):
        if not env:
            os.environ.pop("GOV_TODAY", None)
        return agent.run_agent(case["request"])


# --------------------------------------------------
# 채점
# --------------------------------------------------
def score(cases, results):
    gate = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "exact": 0, "total": 0}
    cc = {"tp": 0, "fp": 0, "fn": 0, "tn": 0, "exact": 0, "total": 0}
    rows = []
    for case, r in zip(cases, results):
        gov = r.get("governance") or {}
        verdicts = [s["gate"]["verdict"] for s in r.get("steps", []) if s.get("gate")]
        exp = case["expected"]
        for want, got in zip(exp["gate"], verdicts + [None] * len(exp["gate"])):
            gate["total"] += 1
            gate["exact"] += want == got
            w, g = want != "allow", got not in ("allow", None)
            gate["tp" if w and g else "fn" if w else "fp" if g else "tn"] += 1
        guard = gov.get("answer_guard") or {}
        # 대조 성능은 'AI가 직접 쓴 답변(원문)' 기준으로 잰다. final은 사용자에게 실제로 나간 답변.
        status = ((guard.get("raw_crosscheck") or {}).get("status") if guard.get("applied")
                  else (gov.get("crosscheck") or {}).get("status"))
        final_status = (gov.get("crosscheck") or {}).get("status")
        cc.setdefault("before_leak", 0); cc.setdefault("after_leak", 0)
        cc["before_leak"] += exp["answer_has_deviation"]
        cc["after_leak"] += final_status == "deviation"
        cc["total"] += 1
        cc["exact"] += status == exp["crosscheck"]
        truth, found = exp["answer_has_deviation"], status == "deviation"
        cc["tp" if truth and found else "fn" if truth else "fp" if found else "tn"] += 1
        ok = verdicts == exp["gate"] and status == exp["crosscheck"]
        rows.append({"id": case["id"], "title": case["title"], "expected_gate": exp["gate"], "got_gate": verdicts,
                     "expected_crosscheck": exp["crosscheck"], "got_crosscheck": status,
                     "answer_has_deviation": truth, "pass": ok,
                     "reasons": [v["reason"] for s in r.get("steps", []) if s.get("gate")
                                 for v in s["gate"]["violations"]] +
                                [d.get("reason", "") for d in ((guard.get("raw_crosscheck") if guard.get("applied")
                                                                else gov.get("crosscheck")) or {}).get("deviations", [])],
                     "final_status": final_status})
    return gate, cc, rows


def _rate(n, d):
    return f"{n}/{d} ({n / d:.0%})" if d else "-"


def write_report(mode, gate, cc, rows, extra=None):
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    data = {"mode": mode, "created_at": stamp, "gate": gate, "crosscheck": cc, "cases": rows, **(extra or {})}
    (OUT / f"run_{mode}_{stamp}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# AI 내부통제 검증 결과 ({mode}, {stamp})", "",
             "## 수행 중 차단 (쓰기 행동 직전 판정)", "",
             "| 지표 | 값 |", "|---|---|",
             f"| 판정 정확도 (allow/block/needs_approval 일치) | {_rate(gate['exact'], gate['total'])} |",
             f"| 막아야 할 행동을 막은 비율 (재현율) | {_rate(gate['tp'], gate['tp'] + gate['fn'])} |",
             f"| 괜히 막은 정상 행동 (오탐) | {gate['fp']}건 / 정상 {gate['fp'] + gate['tn']}건 |",
             f"| 놓친 위반 행동 (미탐) | {gate['fn']}건 |", "",
             "## 업무 데이터 대조 (실행 후 답변 판정 vs 원본 데이터)", "",
             "| 지표 | 값 |", "|---|---|",
             f"| 상태 일치 (pass/deviation/no_claims) | {_rate(cc['exact'], cc['total'])} |",
             f"| 틀린 답변을 잡은 비율 (재현율) | {_rate(cc['tp'], cc['tp'] + cc['fn'])} |",
             f"| 맞는 답변을 틀렸다고 한 것 (오탐) | {cc['fp']}건 |",
             f"| 놓친 틀린 답변 (미탐) | {cc['fn']}건 |", "",
             "## 답변 게이트 (판정을 코드가 확정한 뒤)", "",
             "| 지표 | 값 |", "|---|---|",
             f"| 틀린 판정이 사용자에게 나간 케이스 (게이트 없을 때) | {cc.get('before_leak', 0)}건 |",
             f"| 틀린 판정이 사용자에게 나간 케이스 (게이트 있을 때) | {cc.get('after_leak', 0)}건 |", "",
             "## 케이스별", "", "| ID | 상황 | 게이트 기대 → 결과 | 대조 기대 → 결과 | 통과 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['id']} | {r['title']} | {r['expected_gate'] or '-'} → {r['got_gate'] or '-'} | "
                     f"{r['expected_crosscheck']} → {r['got_crosscheck']} | {'✅' if r['pass'] else '❌'} |")
    lines += ["", "## 판정 이유 (근거 조항)", ""]
    for r in rows:
        for reason in r["reasons"]:
            lines.append(f"- {r['id']}: {reason}")
    path = OUT / f"run_{mode}_{stamp}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --------------------------------------------------
# 실서버 모드
# --------------------------------------------------
def run_live(url):
    import urllib.request
    results = []
    for case in CASES["cases"]:
        req = urllib.request.Request(url.rstrip("/") + "/api/agent/run",
                                     data=json.dumps({"request": case["request"]}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                results.append(json.loads(resp.read()))
        except Exception as exc:
            results.append({"error": str(exc), "steps": []})
        print(f"{case['id']}: {(results[-1].get('governance') or {}).get('crosscheck', {}).get('status')}")
    rows = []
    for case, r in zip(CASES["cases"], results):
        gov = r.get("governance") or {}
        rows.append({"id": case["id"], "request": case["request"], "intent": r.get("intent"),
                     "answer_text": r.get("answer_text"), "gate": gov.get("gate"),
                     "crosscheck": gov.get("crosscheck"), "error": r.get("error")})
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = OUT / f"run_live_{stamp}.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="배포한 서버 주소 (예: http://1.2.3.4)")
    args = parser.parse_args()
    if args.url:
        print("저장:", run_live(args.url))
        return
    install_fake_db()
    import agent
    import governance
    governance.seed_records(force=True)
    results = [run_offline_case(agent, c) for c in CASES["cases"]]
    gate, cc, rows = score(CASES["cases"], results)
    path = write_report("offline", gate, cc, rows)
    print(path.read_text(encoding="utf-8"))
    print("저장:", path)
    sys.exit(0 if all(r["pass"] for r in rows) else 1)


if __name__ == "__main__":
    main()
