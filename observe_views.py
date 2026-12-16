"""관측·평가 화면 (작은 Langfuse + 작은 Braintrust)

  /runs              agent_runs 실행 목록
  /runs/<run_id>     실행 하나의 단계별 타임라인 (agent_runs.steps + tool_logs)
  /evals             results/regression 실행 결과 목록
  /evals/compare     두 실행을 케이스별로 나란히 비교 (기본: baseline vs 최신)

주의: 로그와 입력값이 그대로 보이는 화면이라 로컬 개발용이다. 배포할 때는 인증을 붙이거나 빼야 한다.
"""
import json
import re
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, abort, render_template, request

from database import agent_runs_collection, tool_logs_collection
from run_checks import suspicious_reasons

bp = Blueprint("observe", __name__)

REGRESSION_DIR = Path(__file__).resolve().parent / "results" / "regression"
RUN_FILE = re.compile(r"^(run_\d{8}_\d{6}|baseline)\.json$")

_CASES_FILE = Path(__file__).resolve().parent / "data" / "regression_cases.json"


def _case_info():
    """케이스 id -> {request, note} (원문 질문/설명). 화면에 사람이 읽을 맥락을 붙이는 용도."""
    try:
        cases = json.loads(_CASES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {c["id"]: {"request": c.get("request", ""), "note": c.get("note", "")} for c in cases}


# --------------------------------------------------
# 관측: 실행 목록 / 실행 상세
# --------------------------------------------------
@bp.route("/runs")
def runs_page():
    query = {}
    stopped_by = request.args.get("stopped_by")
    intent = request.args.get("intent")
    failed = request.args.get("failed")
    engine = request.args.get("engine")
    suspect = request.args.get("suspect")
    if stopped_by:
        query["stopped_by"] = stopped_by
    if intent:
        query["intent"] = intent
    if failed == "1":
        query["failures.0"] = {"$exists": True}
    if engine:
        # 기존 실행(agent.py가 engine 태그를 붙이기 전 기록)은 "custom"으로 간주한다.
        query["engine"] = engine if engine != "custom" else {"$in": ["custom", None]}

    docs = list(agent_runs_collection.find(query).sort("started_at", -1).limit(300 if suspect == "1" else 100))
    runs = []
    for d in docs:
        checks = suspicious_reasons(d)
        if suspect == "1" and not checks:
            continue
        m = d.get("metrics") or {}
        runs.append({
            "id": str(d["_id"]),
            "started_at": d.get("started_at"),
            "request": (d.get("request") or "")[:80],
            "intent": d.get("intent") or "-",
            "engine": d.get("engine") or "custom",
            "stopped_by": d.get("stopped_by") or d.get("status") or "-",
            "used_tools": d.get("used_tools") or [],
            "failures": len(d.get("failures") or []),
            "iterations": d.get("iterations"),
            "elapsed_ms": d.get("elapsed_ms"),
            "llm_calls": m.get("llm_calls"),
            "tokens": m.get("tokens_total"),
            "cost": m.get("est_cost_usd"),
            "checks": checks,
        })
    runs = runs[:100]

    # 필터 버튼용 값 목록
    stop_values = sorted(v for v in agent_runs_collection.distinct("stopped_by") if v)
    intent_values = sorted(v for v in agent_runs_collection.distinct("intent") if v)
    engine_values = sorted({(v or "custom") for v in agent_runs_collection.distinct("engine")} | {"custom"})
    total = agent_runs_collection.count_documents({})
    return render_template("runs.html", runs=runs, total=total,
                           stop_values=stop_values, intent_values=intent_values, engine_values=engine_values,
                           current={"stopped_by": stopped_by, "intent": intent, "failed": failed, "engine": engine,
                                    "suspect": suspect})


@bp.route("/runs/<run_id>")
def run_detail_page(run_id):
    try:
        doc = agent_runs_collection.find_one({"_id": ObjectId(run_id)})
    except InvalidId:
        abort(404)
    if not doc:
        abort(404)

    tool_logs = list(tool_logs_collection.find({"run_id": run_id}).sort("created_at", 1))
    logs = [{
        "time": t.get("created_at"),
        "tool": t.get("tool_name"),
        "status": t.get("status"),
        "count": t.get("result_count"),
        "ms": t.get("processing_time_ms"),
        "error_code": t.get("error_code"),
        "error": t.get("error"),
        "error_detail": t.get("error_detail"),
        "arguments": json.dumps(t.get("arguments"), ensure_ascii=False, default=str)[:300],
    } for t in tool_logs]

    steps = []
    for s in doc.get("steps") or []:
        steps.append({
            **s,
            "input_text": json.dumps(s.get("input"), ensure_ascii=False, default=str)[:300],
        })

    gov = None
    if doc.get("governance") or doc.get("intent") == "kpi":
        import governance
        gov = governance.analyze_runs([doc])["runs"][0]

    return render_template("run_detail.html", run=doc, run_id=run_id, steps=steps, logs=logs,
                           metrics=doc.get("metrics") or {},
                           failures=doc.get("failures") or [],
                           sources=doc.get("sources") or [],
                           checks=suspicious_reasons(doc), gov=gov)


# --------------------------------------------------
# 내부통제: 기준 이탈만 모아 보기 + 통계 (governance.py)
# --------------------------------------------------
@bp.route("/governance")
def governance_page():
    import governance
    show = request.args.get("show", "issues")   # issues(기본) | deviation | blocked | approval | no_claims | all
    docs = list(agent_runs_collection.find(
        {"$or": [{"governance": {"$exists": True}}, {"intent": "kpi"}]},
        {"request": 1, "intent": 1, "answer_text": 1, "answer": 1, "steps": 1, "governance": 1, "started_at": 1},
    ).sort("started_at", -1).limit(500))
    report = governance.analyze_runs(docs)
    keep = {
        "issues": lambda r: r["status"] == "deviation" or r["blocked"] or r["approval"] or r.get("guarded"),
        "deviation": lambda r: r["status"] == "deviation",
        "blocked": lambda r: r["blocked"],
        "approval": lambda r: r["approval"],
        "no_claims": lambda r: r["status"] == "no_claims",
        "all": lambda r: True,
    }.get(show, lambda r: True)
    runs = [r for r in report["runs"] if keep(r)]
    return render_template("governance.html", nav="governance", report=report, runs=runs, show=show,
                           approvals=governance.pending_approvals(), rules=governance.RULES)


# --------------------------------------------------
# 평가: 회귀 테스트 결과 목록 / 두 실행 비교
# --------------------------------------------------
def _load_run(name):
    if not RUN_FILE.match(name):
        abort(404)
    path = REGRESSION_DIR / name
    if not path.exists():
        abort(404)
    return json.loads(path.read_text(encoding="utf-8"))


def _summary(rows):
    total = len(rows)
    passed = sum(1 for r in rows if r.get("pass"))
    elapsed = [r.get("elapsed_ms") or 0 for r in rows]
    cost = sum(((r.get("metrics") or {}).get("est_cost_usd") or 0) for r in rows)
    tokens = sum(((r.get("metrics") or {}).get("tokens_total") or 0) for r in rows)
    return {
        "total": total, "passed": passed,
        "rate": round(passed / total * 100, 1) if total else 0,
        "avg_ms": round(sum(elapsed) / total) if total else 0,
        "cost": round(cost, 6), "tokens": tokens,
    }


def _run_files():
    if not REGRESSION_DIR.exists():
        return []
    files = sorted((p.name for p in REGRESSION_DIR.glob("*.json") if RUN_FILE.match(p.name)), reverse=True)
    # baseline은 맨 위에
    return sorted(files, key=lambda n: n != "baseline.json")


def _label(name):
    if name == "baseline.json":
        return "기준선 (baseline)"
    m = re.match(r"run_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})", name)
    return f"{m[1]}-{m[2]}-{m[3]} {m[4]}:{m[5]}:{m[6]}" if m else name


@bp.route("/evals")
def evals_page():
    items = []
    for name in _run_files():
        rows = _load_run(name)
        items.append({"name": name, "label": _label(name), "ids": [r.get("id") for r in rows], **_summary(rows)})
    return render_template("evals.html", items=items)


@bp.route("/evals/compare")
def evals_compare_page():
    files = _run_files()
    if not files:
        return render_template("evals_compare.html", rows=[], a=None, b=None, files=[])
    runs_only = [f for f in files if f != "baseline.json"]
    a = request.args.get("a") or ("baseline.json" if "baseline.json" in files else files[-1])
    b = request.args.get("b") or (runs_only[0] if runs_only else files[0])
    rows_a = {r["id"]: r for r in _load_run(a)}
    rows_b = {r["id"]: r for r in _load_run(b)}
    cases = _case_info()

    rows = []
    for cid in list(dict.fromkeys(list(rows_a) + list(rows_b))):
        ra, rb = rows_a.get(cid), rows_b.get(cid)
        pa = ra.get("pass") if ra else None
        pb = rb.get("pass") if rb else None
        if ra is None or rb is None:
            # "변화 없음"이 아니라 "비교할 데이터 자체가 없음" (그 실행 파일이 이 케이스를 안 돌림)
            change = "no_data"
        elif pa is True and pb is False:
            change = "regressed"
        elif pa is False and pb is True:
            change = "fixed"
        elif rb.get("elapsed_ms", 0) > ra.get("elapsed_ms", 0) * 1.5 + 2000:
            change = "slower"
        else:
            change = "same"
        info = cases.get(cid, {})
        rows.append({"id": cid, "a": ra, "b": rb, "change": change,
                     "request": info.get("request", ""), "note": info.get("note", "")})

    # 변화가 있는 케이스를 위로: 새로 깨짐 > 느려짐 > 새로 통과 > 데이터 없음 > 변화없음
    priority = {"regressed": 0, "slower": 1, "fixed": 2, "no_data": 3, "same": 4}
    rows.sort(key=lambda r: priority.get(r["change"], 9))

    changed_count = sum(1 for r in rows if r["change"] not in ("same", "no_data"))
    counts = {
        "regressed": sum(1 for r in rows if r["change"] == "regressed"),
        "fixed": sum(1 for r in rows if r["change"] == "fixed"),
        "slower": sum(1 for r in rows if r["change"] == "slower"),
        "no_data": sum(1 for r in rows if r["change"] == "no_data"),
        "same": sum(1 for r in rows if r["change"] == "same"),
    }

    return render_template("evals_compare.html", rows=rows, a=a, b=b, files=files,
                           label=_label, sum_a=_summary(list(rows_a.values())),
                           sum_b=_summary(list(rows_b.values())),
                           changed_count=changed_count, counts=counts)


# --------------------------------------------------
# 템플릿 필터: MongoDB의 UTC 시각을 한국 시간으로
# --------------------------------------------------
from datetime import timedelta  # noqa: E402


@bp.app_template_filter("kst")
def kst(dt, fmt="%m-%d %H:%M:%S"):
    if not dt:
        return "-"
    try:
        return (dt + timedelta(hours=9)).strftime(fmt)
    except Exception:
        return str(dt)
