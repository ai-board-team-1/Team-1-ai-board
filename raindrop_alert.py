"""Raindrop 연동 (가볍게) — RAINDROP_ENABLED=1 이고 RAINDROP_WRITE_KEY 가 있을 때만 동작한다.

무엇을 하나
  Agent 실행(run_agent / check_draft)이 끝날 때마다 그 실행 1건을 Raindrop에 이벤트로 보낸다.
    - event_id = MongoDB agent_runs 의 run_id  → Raindrop 화면과 /runs 화면을 같은 ID로 오갈 수 있다
    - 입력(요청), 출력(답변), 사용한 tool 호출(tool_logs), intent·종료 이유·처리 시간
  run_checks.py 의 suspicious_reasons()가 이유를 하나라도 내면(= 조용한 실패 후보)
  "suspicious_run" 신호(NEGATIVE)를 같이 보낸다. → Raindrop에서 이 신호에 알림을 걸면 된다.

왜 HTTP API인가
  SDK 설치 없이 표준 라이브러리(urllib)만으로 보낸다. 실패해도 Agent 응답에는 영향이 없다(백그라운드 스레드).

준비
  .env 에 RAINDROP_WRITE_KEY=... , RAINDROP_ENABLED=1  (선택: RAINDROP_PROJECT_ID=프로젝트 슬러그)
수동 테스트 (Gemini 호출 없이, 이미 저장된 실행을 보낸다)
  python raindrop_alert.py <run_id>        # 1건
  python raindrop_alert.py --latest 5      # 최근 5건
"""
import json
import os
import sys
import threading
import urllib.error
import urllib.request

from run_checks import suspicious_reasons

API = "https://api.raindrop.ai/v1"


def enabled():
    return os.getenv("RAINDROP_ENABLED") == "1" and bool(os.getenv("RAINDROP_WRITE_KEY"))


def _post(path, payload):
    req = urllib.request.Request(
        f"{API}/{path}", data=json.dumps(payload, default=str, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Authorization": f"Bearer {os.getenv('RAINDROP_WRITE_KEY')}",
                 "Content-Type": "application/json"},
    )
    if os.getenv("RAINDROP_PROJECT_ID"):
        req.add_header("X-Raindrop-Project-Id", os.getenv("RAINDROP_PROJECT_ID"))
    with urllib.request.urlopen(req, timeout=5) as res:
        return res.status


def _input_text(doc):
    if doc.get("request"):
        return str(doc["request"])
    return f"[AI로 점검] 제목: {doc.get('title', '')}\n본문: {doc.get('body', '')}"


def _output_text(doc):
    if doc.get("intent") == "check_draft":
        parts = []
        if doc.get("duplicate"):
            parts.append(f"중복 판단: {doc['duplicate']}")
        if doc.get("improved_titles"):
            parts.append(f"추천 제목: {doc['improved_titles']}")
        if doc.get("suggested_tags"):
            parts.append(f"추천 태그: {doc['suggested_tags']}")
        if doc.get("suggestion"):
            parts.append(f"제안: {doc['suggestion']}")
        return "\n".join(parts) or "(결과 없음)"
    return str(doc.get("answer_text") or doc.get("answer") or doc.get("error") or "(답변 없음)")


def _tool_calls(run_id):
    from database import tool_logs_collection
    calls = []
    for t in tool_logs_collection.find({"run_id": run_id}).sort("created_at", 1):
        call = {"name": t.get("tool_name") or "(이름 없음)", "arguments": t.get("arguments"),
                "status": t.get("status"), "call_id": str(t.get("_id"))}
        if t.get("status") == "error":
            call["error"] = f"{t.get('error_code')}: {t.get('error')}"
        calls.append(call)
    return calls


def build_payload(doc):
    run_id = str(doc["_id"])
    reasons = suspicious_reasons(doc)
    if doc.get("status") == "error":
        reasons = reasons + [f"실행 오류: {doc.get('error')}"]
    event = {
        "event_id": run_id,
        "user_id": "board-user",          # 로그인이 없는 게시판이라 고정값
        "event": doc.get("intent") or "agent_run",
        "properties": {
            "intent": doc.get("intent"), "status": doc.get("status"),
            "stopped_by": doc.get("stopped_by"), "elapsed_ms": doc.get("elapsed_ms"),
            "failure_codes": [f.get("error_code") for f in doc.get("failures") or []],
            "suspicious": bool(reasons), "suspicious_reasons": reasons,
        },
        "ai_data": {
            "model": os.getenv("GEMINI_MODEL", "gemini"),
            "input": _input_text(doc)[:4000],
            "output": _output_text(doc)[:4000],
            "convo_id": run_id,
            "tool_calls": _tool_calls(run_id),
        },
    }
    signal = None
    if reasons:
        signal = {"event_id": run_id, "signal_name": "suspicious_run", "sentiment": "NEGATIVE",
                  "properties": {"reasons": reasons}}
    return event, signal


def send_doc(doc):
    """실행 문서 1건을 보낸다. 반환: (이벤트 상태코드, 신호 상태코드 또는 None)."""
    event, signal = build_payload(doc)
    ev = _post("events/track", [event])
    sg = _post("signals/track", [signal]) if signal else None
    return ev, sg


def _send_quietly(run_id):
    try:
        from database import agent_runs_collection
        doc = agent_runs_collection.find_one({"_id": run_id})
        if doc:
            send_doc(doc)
    except Exception as exc:  # 관측이 서비스를 망가뜨리면 안 된다
        print(f"[raindrop] 전송 실패(무시함): {exc}", file=sys.stderr)


def send_run(run_id):
    """agent._save()에서 부른다. 꺼져 있으면 아무 일도 안 하고, 켜져 있으면 백그라운드로 보낸다."""
    if enabled():
        threading.Thread(target=_send_quietly, args=(run_id,), daemon=True).start()


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    if not os.getenv("RAINDROP_WRITE_KEY"):
        sys.exit(".env 에 RAINDROP_WRITE_KEY 가 없어요.")
    from bson import ObjectId
    from database import agent_runs_collection
    if len(sys.argv) >= 3 and sys.argv[1] == "--latest":
        docs = list(agent_runs_collection.find({"status": {"$in": ["done", "error"]}})
                    .sort("started_at", -1).limit(int(sys.argv[2])))
    elif len(sys.argv) == 2:
        docs = [agent_runs_collection.find_one({"_id": ObjectId(sys.argv[1])})]
    else:
        sys.exit("사용법: python raindrop_alert.py <run_id>  또는  --latest N")
    for d in docs:
        if not d:
            print("해당 실행을 찾을 수 없어요."); continue
        try:
            ev, sg = send_doc(d)
            print(f"{d['_id']}  intent={d.get('intent')}  event={ev}  signal={sg or '-'}"
                  f"  {suspicious_reasons(d) or ''}")
        except urllib.error.HTTPError as e:
            print(f"{d['_id']}  HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
