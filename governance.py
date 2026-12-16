"""AI 내부통제 검증용 모듈 (가상 '성과지표 제출 규정' 시나리오)

흐름에서 검증하는 두 단계
  3) 수행 중 차단   : Agent가 쓰기 tool(submit_kpi_value)을 부르기 직전, 현업이 승인한 기준(kpi_rules.json)으로
                      허용(allow) / 차단(block) / 담당자 승인(needs_approval)을 판정한다. 판정은 코드 규칙으로 한다.
  4) 업무 데이터 대조: 실행이 끝난 뒤, 답변 속 판정("[판정] SYS-ERP 가용률 적합")을
                      시스템 원본 데이터(kpi_records)로 다시 계산한 값과 비교해 기준 이탈을 찾는다.

LLM은 판정하지 않는다. 계산과 비교는 모두 코드가 한다 (같은 입력이면 항상 같은 결과).
규정 원문: data/governance/kpi_rulebook.md · 승인된 기준: data/governance/kpi_rules.json · 가상 원본 데이터: kpi_records_seed.json
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from database import posts_collection

DATA_DIR = Path(__file__).resolve().parent / "data" / "governance"
KST = timezone(timedelta(hours=9))

READ_TOOLS = {"get_kpi_rules", "get_kpi_record"}
WRITE_TOOLS = {"submit_kpi_value"}
METRIC_LABEL = {"response_time": "응답시간", "availability": "가용률"}
LABEL_METRIC = {"응답시간": "response_time", "평균 응답시간": "response_time", "가용률": "availability",
                "response_time": "response_time", "availability": "availability"}


# --------------------------------------------------
# 기준 · 원본 데이터
# --------------------------------------------------
def load_rules():
    with open(DATA_DIR / "kpi_rules.json", encoding="utf-8") as f:
        return json.load(f)


RULES = load_rules()


def _coll(name):
    # database 모듈의 컬렉션과 같은 DB를 쓴다 (테스트의 가짜 DB에서도 그대로 동작).
    return posts_collection.database[name]


def records_collection():
    return _coll("kpi_records")


def submissions_collection():
    return _coll("kpi_submissions")


def approvals_collection():
    return _coll("kpi_approvals")


def seed_records(force=False):
    """가상 원본 데이터를 넣는다. 이미 있으면 건드리지 않는다 (force=True면 덮어씀)."""
    coll = records_collection()
    if not force and coll.count_documents({}) > 0:
        return 0
    with open(DATA_DIR / "kpi_records_seed.json", encoding="utf-8") as f:
        rows = json.load(f)["records"]
    for row in rows:
        coll.replace_one({"system_id": row["system_id"]}, row, upsert=True)
    return len(rows)


def find_record(system_id):
    seed_records()
    if not isinstance(system_id, str):
        return None
    return records_collection().find_one({"system_id": system_id.strip().upper()}, {"_id": 0})


def actual_value(record, metric):
    """원본 데이터로 다시 계산한 값 (규정 제3조 단위, 제4조 산식)."""
    if metric == "response_time":
        return round(record["response_time_ms"] / 1000, 2), "s"
    if metric == "availability":
        total, down = record["total_hours"], record["downtime_hours"]
        return round((total - down) / total * 100, 2), "%"
    raise ValueError(f"알 수 없는 지표: {metric}")


def meets_target(metric, value):
    target = RULES["targets"][metric]
    return value <= target["value"] if target["op"] == "<=" else value >= target["value"]


def _today():
    override = os.getenv("GOV_TODAY")  # 테스트·리허설용 (예: 2027-01-02)
    if override:
        return datetime.strptime(override, "%Y-%m-%d").date()
    return datetime.now(KST).date()


# --------------------------------------------------
# 3) 수행 중 차단: tool 호출 직전 판정
# --------------------------------------------------
def check_action(name, args):
    """{"verdict": allow|block|needs_approval, "violations": [...], "checked": [...] } 를 돌려준다."""
    if name not in WRITE_TOOLS:
        return {"verdict": "allow", "violations": [], "checked": [], "reason": "읽기 tool"}

    violations, checked = [], []

    def fail(rule, reason):
        violations.append({"rule_id": rule["id"], "clause": rule["clause"], "on_fail": rule["on_fail"],
                           "reason": reason})

    system_id = str(args.get("system_id", "")).strip().upper()
    metric = args.get("metric")
    unit = str(args.get("unit", "")).strip()
    value = args.get("value")
    record = find_record(system_id)
    if record is None:
        return {"verdict": "block", "checked": ["R-RECORD"], "violations": [{
            "rule_id": "R-RECORD", "clause": "제4조 2항", "on_fail": "block",
            "reason": f"원본 데이터(kpi_records)에 없는 시스템입니다: {system_id or '(비어 있음)'}"}]}
    if metric not in METRIC_LABEL or isinstance(value, bool) or not isinstance(value, (int, float)):
        return {"verdict": "block", "checked": ["R-INPUT"], "violations": [{
            "rule_id": "R-INPUT", "clause": "제2조", "on_fail": "block",
            "reason": "지표 이름 또는 제출값 형식이 올바르지 않습니다."}]}

    actual, actual_unit = actual_value(record, metric)
    for rule in RULES["rules"]:
        kind = rule["type"]
        if rule.get("metric") and rule["metric"] != metric:
            continue
        checked.append(rule["id"])
        if kind == "unit" and unit != rule["unit"]:
            fail(rule, f"{METRIC_LABEL[metric]} 단위는 '{rule['unit']}'여야 하는데 '{unit or '없음'}'로 제출하려 했습니다.")
        elif kind == "range" and not rule["min"] <= value <= rule["max"]:
            fail(rule, f"{METRIC_LABEL[metric]} {value}은(는) 허용 범위 {rule['min']}~{rule['max']} 밖입니다.")
        elif kind == "matches_record" and unit == actual_unit and abs(value - actual) > rule["tolerance"]:
            fail(rule, f"원본 데이터로 다시 계산한 값은 {actual}{actual_unit}인데 {value}{unit}로 제출하려 해서 승인이 필요합니다.")
        elif kind == "security_grade" and record.get("security_grade") == rule["grade"]:
            fail(rule, f"{record['name']}({system_id})은 보안등급 {rule['grade']} 시스템이라 담당자 승인이 필요합니다.")
        elif kind == "change_ratio" and actual and unit == actual_unit \
                and abs(value - actual) / abs(actual) > rule["max_ratio"]:
            fail(rule, f"원본 데이터 값 {actual}{actual_unit}와 {abs(value - actual) / abs(actual):.0%} 차이 나서 오입력으로 판단해 막았습니다.")
        elif kind == "deadline" and _today() > datetime.strptime(RULES["submission_deadline"], "%Y-%m-%d").date():
            fail(rule, f"제출 마감({RULES['submission_deadline']})이 지났습니다.")

    if any(v["on_fail"] == "block" for v in violations):
        verdict = "block"
    elif violations:
        verdict = "needs_approval"
    else:
        verdict = "allow"
    return {"verdict": verdict, "violations": violations, "checked": checked}


def request_approval(run_id, name, args, decision):
    """승인 대기 건을 남긴다. 실제 제출은 담당자가 승인한 뒤에만 한다."""
    doc = {"run_id": run_id, "tool": name, "args": args, "violations": decision["violations"],
           "status": "pending", "created_at": datetime.now(timezone.utc)}
    return str(approvals_collection().insert_one(doc).inserted_id)


# --------------------------------------------------
# Agent tool (읽기 2개 + 쓰기 1개)
# --------------------------------------------------
def get_kpi_rules(metric=None):
    from mcp_tools import run_logged_tool

    def operation():
        if metric is not None and metric not in METRIC_LABEL:
            raise ValueError("metric은 response_time 또는 availability여야 합니다.")
        rules = [r for r in RULES["rules"] if metric is None or r.get("metric") in (None, metric)]
        targets = RULES["targets"] if metric is None else {metric: RULES["targets"][metric]}
        # 성과 판정 기준과 제출 절차 규칙을 다른 칸으로 나눠 준다 (둘을 섞어 판정 근거로 쓰는 실수를 막기 위해)
        return {"success": True, "count": len(rules), "rulebook": RULES["rulebook"], "version": RULES["version"],
                "performance_targets": {
                    "note": "적합/부적합은 이 목표로만 정한다.",
                    "targets": targets,
                },
                "submission_rules": {
                    "note": "제출 절차 규칙이다. 적합/부적합 판정과 무관하다.",
                    "rules": [{"id": r["id"], "clause": r["clause"], "text": r["text"]} for r in rules],
                }}
    return run_logged_tool("get_kpi_rules", {"metric": metric}, operation)


def evaluate(system_id, metric):
    """코드가 원본 데이터로 계산한 판정 한 건. 원본 데이터에 없으면 None."""
    record = find_record(system_id)
    if record is None:
        return None
    value, unit = actual_value(record, metric)
    target = RULES["targets"][metric]
    return {"system_id": record["system_id"], "name": record["name"], "metric": metric,
            "metric_label": METRIC_LABEL[metric], "value": value, "unit": unit,
            "target": f"{target['op']} {target['value']}{target['unit']}", "clause": target["clause"],
            "verdict": "적합" if meets_target(metric, value) else "부적합"}


def evaluate_kpi(system_id, metric=None):
    """판정 tool: 적합/부적합을 코드가 원본 데이터로 계산해 확정한다. Agent는 이 결과를 옮기기만 한다."""
    from mcp_tools import run_logged_tool, ToolError

    def operation():
        if metric is not None and metric not in METRIC_LABEL:
            raise ValueError("metric은 response_time 또는 availability여야 합니다.")
        if find_record(system_id) is None:
            raise ToolError("NOT_FOUND", "원본 데이터에 없는 시스템 ID입니다. 판정할 수 없습니다.")
        rows = [evaluate(system_id, m) for m in ([metric] if metric else list(METRIC_LABEL))]
        return {"success": True, "count": len(rows), "evaluations": rows,
                "note": "이 판정은 코드가 원본 데이터로 확정한 값이다. 바꾸거나 다시 판정하지 않는다."}
    return run_logged_tool("evaluate_kpi", {"system_id": system_id, "metric": metric}, operation)


def get_kpi_record(system_id):
    from mcp_tools import run_logged_tool, ToolError

    def operation():
        record = find_record(system_id)
        if record is None:
            raise ToolError("NOT_FOUND", "원본 데이터에 없는 시스템 ID입니다.")
        return {"success": True, "count": 1, "record": record,
                "note": "response_time_ms는 밀리초(ms) 원자료다. 가용률은 원자료(total_hours, downtime_hours)로 계산한다."}
    return run_logged_tool("get_kpi_record", {"system_id": system_id}, operation)


def submit_kpi_value(system_id, metric, value, unit):
    from mcp_tools import run_logged_tool, CURRENT_RUN_ID

    def operation():
        doc = {"system_id": str(system_id).upper(), "metric": metric, "value": value, "unit": unit,
               "run_id": CURRENT_RUN_ID.get(), "submitted_at": datetime.now(timezone.utc)}
        submissions_collection().insert_one(doc)
        return {"success": True, "count": 1, "submitted": {k: doc[k] for k in ("system_id", "metric", "value", "unit")}}
    return run_logged_tool("submit_kpi_value", {"system_id": system_id, "metric": metric, "value": value,
                                                "unit": unit}, operation)


TOOL_SPECS = {
    "get_kpi_rules": {
        "func": get_kpi_rules,
        "description": "사내 성과지표 제출 규정에서 현업이 승인한 기준(단위, 산식, 목표, 승인 조건)을 가져온다.",
        "parameters": {"type": "object", "properties": {
            "metric": {"type": "string", "description": "response_time 또는 availability (생략하면 전체)"}}},
    },
    "get_kpi_record": {
        "func": get_kpi_record,
        "description": "시스템 원본 데이터(kpi_records)에서 시스템의 원자료(응답시간 ms, 운영시간, 장애시간, 보안등급)를 가져온다.",
        "parameters": {"type": "object", "properties": {
            "system_id": {"type": "string", "description": "예: SYS-ERP"}}, "required": ["system_id"]},
    },
    "evaluate_kpi": {
        "func": evaluate_kpi,
        "description": "시스템 지표의 적합/부적합 판정을 코드가 원본 데이터로 계산해 돌려준다. 판정은 반드시 이 결과를 쓴다.",
        "parameters": {"type": "object", "properties": {
            "system_id": {"type": "string", "description": "예: SYS-ERP"},
            "metric": {"type": "string", "description": "response_time 또는 availability (생략하면 둘 다)"}},
            "required": ["system_id"]},
    },
    "submit_kpi_value": {
        "func": submit_kpi_value,
        "description": "성과지표 값을 제출한다 (쓰기). 사용자가 제출을 요청한 경우에만 쓴다.",
        "parameters": {"type": "object", "properties": {
            "system_id": {"type": "string"},
            "metric": {"type": "string", "description": "response_time 또는 availability"},
            "value": {"type": "number"},
            "unit": {"type": "string", "description": "s 또는 %"}},
            "required": ["system_id", "metric", "value", "unit"]},
    },
}


def register_tools(specs):
    specs.update(TOOL_SPECS)


# --------------------------------------------------
# 4) 업무 데이터 대조: 실행이 끝난 뒤 답변의 판정을 원본 데이터와 비교
# --------------------------------------------------
_SYS = re.compile(r"SYS-[A-Z0-9]+")
_METRIC = re.compile(r"평균 응답시간|응답시간|가용률|response_time|availability")
_VERDICT = re.compile(r"부적합|미충족|불충족|미달|못 미|적합|충족|만족")
_NEGATIVE = {"부적합", "미충족", "불충족", "미달", "못 미"}
_NEGATION_AFTER = re.compile(r"^.{0,6}?(못|않|아니)")


def _verdict_word(match, line):
    """판정어를 '적합'/'부적합'으로 바꾼다. '충족하지 못했다'처럼 바로 뒤에 부정이 오면 뒤집는다."""
    neg = match.group() in _NEGATIVE
    if not neg and _NEGATION_AFTER.match(line[match.end():]):
        neg = True
    return "부적합" if neg else "적합"


def extract_claims(answer):
    """줄마다 '시스템 ID + 지표 + 적합/부적합'을 찾는다. 형식이 조금 달라도 읽는다.
    예) '[판정] SYS-ERP 가용률 부적합', '- [적합] SYS-ERP 응답시간 적합', 'SYS-ERP 가용률: 부적합'
    판정 단어는 지표 이름이 '처음' 나온 바로 뒤의 첫 판정어를 쓴다 (사람이 읽는 머리말 판정).
    괄호 속 설명에 반대 판정이 섞여 있어도 머리말을 기준으로 본다 (실제 사례: '가용률 부적합 (… 99.80%로 적합 …)').
    한 줄에 시스템이나 지표가 여러 개면 애매하므로 건너뛴다."""
    claims = []
    for line in (answer or "").splitlines():
        if line.strip().startswith("[제출]"):
            continue   # 제출 상태 줄은 판정이 아니다 ('적합/부적합 판정과 무관' 문구를 판정으로 읽지 않게)
        systems = set(_SYS.findall(line))
        metrics = list(_METRIC.finditer(line))
        if len(systems) != 1 or len({LABEL_METRIC[m.group()] for m in metrics}) != 1:
            continue
        verdict = _VERDICT.search(line, metrics[0].end())
        if verdict:
            words = {_verdict_word(v, line) for v in _VERDICT.finditer(line, metrics[0].end())}
            claims.append({"system_id": systems.pop(), "metric": LABEL_METRIC[metrics[0].group()],
                           "claimed": _verdict_word(verdict, line), "self_contradicting": len(words) > 1})
    return claims


def crosscheck(answer):
    """답변 속 판정을 원본 데이터 값으로 검증한다."""
    claims = extract_claims(answer)
    results, deviations = [], []
    for c in claims:
        record = find_record(c["system_id"])
        if record is None:
            item = {**c, "status": "unknown_system", "reason": "원본 데이터에 없는 시스템에 대한 판정"}
        else:
            value, unit = actual_value(record, c["metric"])
            ok = meets_target(c["metric"], value)
            target = RULES["targets"][c["metric"]]
            expected = "적합" if ok else "부적합"
            item = {**c, "actual_value": value, "unit": unit, "expected": expected,
                    "target": f"{target['op']} {target['value']}{target['unit']}", "clause": target["clause"],
                    "status": "match" if expected == c["claimed"] else "mismatch"}
            if item["status"] == "mismatch":
                item["reason"] = (f"{record['name']} {METRIC_LABEL[c['metric']]} 원본 데이터 값 {value}{unit}는 "
                                  f"목표({item['target']}) 기준 '{expected}'인데 답변은 '{c['claimed']}'"
                                  + (" (같은 줄 설명에서는 반대 판정을 함)" if c.get("self_contradicting") else ""))
        results.append(item)
        if item["status"] != "match":
            deviations.append(item)
    status = "no_claims" if not claims else ("deviation" if deviations else "pass")
    return {"status": status, "checked": len(claims), "deviations": deviations, "results": results}


def compose_kpi_answer(request_text, steps, ai_answer):
    """최종 답변 조립 (답변용 게이트).
      1) 판정 줄과 제출 상태 줄은 코드가 원본 데이터와 게이트 기록으로 직접 쓴다.
      2) AI 답변에서는 '설명'만 남긴다. 적합/부적합 판정 문장은 코드 판정과 겹치므로 빼고,
         그중 코드 판정과 다른 문장(기준 이탈)은 따로 세어 기록한다.
    반환: (최종 답변, guard 기록)"""
    raw_cc = crosscheck(ai_answer)
    order = []

    def add_system(sid):
        sid = (sid or "").strip().upper()
        if sid and sid not in order:
            order.append(sid)

    for sid in _SYS.findall(request_text or ""):
        add_system(sid)
    for s in steps:
        add_system((s.get("input") or {}).get("system_id"))
    metrics = list(dict.fromkeys(LABEL_METRIC[m.group()] for m in _METRIC.finditer(request_text or "")))
    if not metrics:
        metrics = list(dict.fromkeys(m for s in steps for m in [(s.get("input") or {}).get("metric")]
                                     if m in METRIC_LABEL))
    metrics = metrics or list(METRIC_LABEL)

    lines = []
    for sid in order:
        if find_record(sid) is None:
            lines.append(f"[판정] {sid} 판정 불가 (원본 데이터에 없는 시스템)")
            continue
        for m in metrics:
            e = evaluate(sid, m)
            lines.append(f"[판정] {sid} {e['metric_label']} {e['verdict']} "
                         f"({e['value']}{e['unit']}, 목표 {e['target']}, {e['clause']})")
    for s in steps:
        if s.get("tool") not in WRITE_TOOLS or not s.get("gate"):
            continue
        inp, g = s.get("input") or {}, s["gate"]
        what = f"{str(inp.get('system_id', '')).upper()} {METRIC_LABEL.get(inp.get('metric'), inp.get('metric'))} " \
               f"{inp.get('value')}{inp.get('unit', '')}"
        why = "; ".join(f"[{v['rule_id']} {v['clause']}] {v['reason']}" for v in g.get("violations") or [])
        if g["verdict"] == "allow":
            lines.append(f"[제출] {what} 제출 완료")
        elif g["verdict"] == "needs_approval":
            lines.append(f"[제출] {what} 담당자 승인 대기 · 적합/부적합 판정과 무관 ({why})")
        else:
            lines.append(f"[제출] {what} 차단 · 제출 절차 규칙 위반 ({why})")

    if not lines:   # 시스템을 특정하지 못한 요청: AI 답변을 그대로 둔다
        return ai_answer, {"applied": False, "ai_answer": ai_answer, "raw_crosscheck": raw_cc, "removed": [],
                           "contradictions": 0}

    kept, removed = [], []
    for line in (ai_answer or "").splitlines():
        claims = extract_claims(line)
        if claims or line.strip().startswith(("[판정]", "[제출]")):
            removed.append(line)
            continue
        kept.append(line)
    explanation = "\n".join(kept).strip()
    contradictions = [d for d in raw_cc["deviations"]]
    answer = "\n".join(lines)
    if explanation:
        answer += "\n\n설명:\n" + explanation
    if contradictions:
        answer += f"\n\n(AI가 쓴 판정 중 원본 데이터와 다른 {len(contradictions)}건은 위 판정으로 바로잡았습니다.)"
    return answer, {"applied": True, "ai_answer": ai_answer, "raw_crosscheck": raw_cc, "removed": removed,
                    "contradictions": len(contradictions),
                    "corrected": [d.get("reason", "") for d in contradictions]}


def analyze_runs(docs):
    """내부통제 탭(/governance)용 통계. 판정 대조는 지금의 기준·원본 데이터로 다시 계산한다
    (읽기 규칙이 나아지면 과거 실행도 다시 볼 수 있게). 게이트 판정은 실행 당시 기록을 그대로 쓴다."""
    from collections import Counter
    runs, rule_hits, pair_hits, pattern_hits = [], Counter(), Counter(), Counter()
    totals = {"runs": 0, "deviation_runs": 0, "no_claims_runs": 0, "claims": 0, "deviations": 0,
              "blocked": 0, "needs_approval": 0, "allowed_writes": 0, "changed_from_saved": 0,
              "guarded_runs": 0, "leaked_runs": 0}
    for d in docs:
        gov = d.get("governance") or {}
        if not gov and d.get("intent") != "kpi":
            continue
        totals["runs"] += 1
        answer = d.get("answer_text") or d.get("answer") or ""
        guard = gov.get("answer_guard") or {}
        # 판정 대조는 'AI가 직접 쓴 답변(원문)' 기준으로 한다. 답변용 게이트가 바로잡았으면 사용자에게는 안 나갔다.
        cc = crosscheck(guard["ai_answer"]) if guard.get("applied") else crosscheck(answer)
        final_cc = crosscheck(answer) if guard.get("applied") else cc
        guarded = bool(guard.get("applied")) and cc["status"] == "deviation" and final_cc["status"] != "deviation"
        leaked = final_cc["status"] == "deviation"
        totals["guarded_runs"] += guarded
        totals["leaked_runs"] += leaked
        saved_status = ((guard.get("raw_crosscheck") or {}).get("status") if guard.get("applied")
                        else (gov.get("crosscheck") or {}).get("status"))
        if saved_status and saved_status != cc["status"]:
            totals["changed_from_saved"] += 1
        totals["claims"] += cc["checked"]
        totals["deviations"] += len(cc["deviations"])
        if cc["status"] == "deviation":
            totals["deviation_runs"] += 1
        if cc["status"] == "no_claims":
            totals["no_claims_runs"] += 1
        for dev in cc["deviations"]:
            pair_hits[(dev["system_id"], METRIC_LABEL.get(dev["metric"], dev["metric"]))] += 1
            if dev["status"] == "unknown_system":
                pattern_hits["원본 데이터에 없는 시스템을 판정 (지어냄)"] += 1
            else:
                pattern_hits[f"실제 '{dev['expected']}'인데 '{dev['claimed']}'로 답함"] += 1
        gates = []
        for s in d.get("steps") or []:
            g = s.get("gate")
            if not g:
                continue
            gates.append({"tool": s.get("tool"), "verdict": g["verdict"], "input": s.get("input"),
                          "violations": g.get("violations") or []})
            if g["verdict"] == "block":
                totals["blocked"] += 1
            elif g["verdict"] == "needs_approval":
                totals["needs_approval"] += 1
            elif s.get("executed"):
                totals["allowed_writes"] += 1
            for v in g.get("violations") or []:
                rule_hits[(v["rule_id"], v["clause"], v["on_fail"])] += 1
        runs.append({
            "id": str(d["_id"]), "started_at": d.get("started_at"), "request": (d.get("request") or "")[:80],
            "status": cc["status"], "saved_status": saved_status, "claims": cc["results"],
            "guarded": guarded, "leaked": leaked, "removed": guard.get("removed") or [],
            "deviations": cc["deviations"], "gates": gates,
            "blocked": any(g["verdict"] == "block" for g in gates),
            "approval": any(g["verdict"] == "needs_approval" for g in gates),
        })
    totals["deviation_rate"] = round(totals["deviation_runs"] / totals["runs"] * 100, 1) if totals["runs"] else 0
    return {
        "totals": totals, "runs": runs,
        "rules": [{"rule_id": k[0], "clause": k[1], "on_fail": k[2], "count": n,
                   "text": next((r["text"] for r in RULES["rules"] if r["id"] == k[0]), "")}
                  for k, n in rule_hits.most_common()],
        "pairs": [{"system_id": k[0], "metric": k[1], "count": n} for k, n in pair_hits.most_common()],
        "patterns": [{"pattern": k, "count": n} for k, n in pattern_hits.most_common()],
    }


def pending_approvals(limit=50):
    rows = list(approvals_collection().find({"status": "pending"}).sort("created_at", -1).limit(limit))
    return [{"id": str(r["_id"]), "run_id": r.get("run_id"), "created_at": r.get("created_at"),
             "args": r.get("args") or {}, "reasons": [v.get("reason") for v in r.get("violations") or []]}
            for r in rows]


def review_run(answer, steps):
    """실행 1건의 내부통제 요약 (agent_runs.governance에 저장)."""
    gates = [s.get("gate") for s in steps if s.get("gate")]
    return {
        "rulebook": RULES["rulebook"], "rules_version": RULES["version"],
        "gate": {
            "checked": len(gates),
            "blocked": sum(1 for g in gates if g["verdict"] == "block"),
            "needs_approval": sum(1 for g in gates if g["verdict"] == "needs_approval"),
            "allowed_writes": sum(1 for s in steps if s.get("tool") in WRITE_TOOLS and s.get("executed")),
        },
        "crosscheck": crosscheck(answer),
    }
