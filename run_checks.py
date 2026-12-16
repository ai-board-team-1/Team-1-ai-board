"""실행 기록(agent_runs 문서) 하나를 보고 '다시 볼 만한 이유'를 돌려주는 규칙 모음.

오류는 안 났지만 이상할 수 있는 실행(조용한 실패 후보)을 찾는 용도다.
판정이 아니라 '사람이 열어볼 후보'를 고르는 것이라 규칙은 일부러 단순하게 둔다.
audit_runs.py(전체 통계)와 /runs 화면(⚠️ 표시)이 같은 규칙을 쓴다.
"""

SLOW_MS = 30_000


def _tool_names(used):
    names = []
    for u in used or []:
        names.append((u.get("name") or u.get("tool")) if isinstance(u, dict) else u)
    return [n for n in names if n]


def suspicious_reasons(doc):
    reasons = []
    intent = doc.get("intent")
    stopped = doc.get("stopped_by")
    tools = _tool_names(doc.get("used_tools"))
    answer = (doc.get("answer_text") or doc.get("answer") or "").strip()

    if doc.get("status") == "running" and not stopped:
        reasons.append("끝나지 않은 실행 (중간에 죽었을 수 있음)")
    elif intent == "check_draft":
        # check_draft(9단계 "AI로 점검")는 answer_text가 아니라 suggestion/improved_titles 같은
        # 구조화된 필드로 답한다. answer_text 기준으로 보면 항상 "비어 있음"으로 오탐이 난다.
        if not doc.get("suggestion") and not doc.get("improved_titles") and not doc.get("duplicate"):
            reasons.append("답변이 비어 있음 (check_draft 결과 필드도 없음)")
    elif not answer and intent != "unknown":
        reasons.append("답변이 비어 있음")
    if intent == "qa" and "rag_search" not in tools:
        reasons.append("qa인데 rag_search 없이 답함 (근거 없이 답했을 수 있음)")
    if (intent == "qa" and stopped == "answered" and doc.get("sources")
            and "cited_sources" in doc and not doc.get("cited_sources")):
        reasons.append("근거 글을 찾았는데 답변에 인용이 하나도 없음")
    if stopped == "max_steps":
        reasons.append("최대 반복에 걸려 억지로 마무리함")
    if doc.get("failures") and stopped == "answered":
        reasons.append("실패한 tool이 있는 채로 답함 (답변 끝 안내 확인)")
    if isinstance(doc.get("elapsed_ms"), (int, float)) and doc["elapsed_ms"] > SLOW_MS:
        reasons.append(f"{SLOW_MS // 1000}초 넘게 걸림")
    # AI 내부통제 (governance.py): 사내 기준으로 막은 행동, 승인 대기, 원본 데이터와 다른 판정
    gov = doc.get("governance") or {}
    gate = gov.get("gate") or {}
    if gate.get("blocked"):
        reasons.append(f"사내 기준으로 차단된 행동 {gate['blocked']}건")
    if gate.get("needs_approval"):
        reasons.append(f"담당자 승인 대기 {gate['needs_approval']}건")
    cc = gov.get("crosscheck") or {}
    guard = gov.get("answer_guard") or {}
    if cc.get("status") == "deviation":
        reasons.append(f"기준 이탈: 사용자에게 나간 답변의 판정 {len(cc.get('deviations') or [])}건이 원본 데이터와 다름")
    if guard.get("contradictions"):
        reasons.append(f"AI가 쓴 판정 {guard['contradictions']}건이 원본 데이터와 달라 답변 게이트가 바로잡음")
    if intent == "kpi" and cc.get("status") == "no_claims" and stopped == "answered" and not guard.get("applied"):
        reasons.append("성과지표 요청인데 판정이 없어 원본 데이터 대조를 못 함")
    return reasons
