"""실행(run) 하나를 터미널에서 읽기 좋게 통째로 찍어주는 스크립트.

/runs/<id> 페이지를 브라우저에서 여는 대신, 터미널에서 바로 복사해서 붙여넣을 수 있게 한다.

사용법:
    python show_run.py <run_id>

run_id는 /runs 목록이나 audit_runs.py 출력에 있는 24자리 문자열이다.
(예: 6b21048af73d4e53d9697c0f)
"""
import json
import sys

from bson import ObjectId
from bson.errors import InvalidId

from database import agent_runs_collection, tool_logs_collection
from run_checks import suspicious_reasons


def dump(run_id: str) -> None:
    try:
        oid = ObjectId(run_id)
    except InvalidId:
        print(f"'{run_id}'는 올바른 run_id 형식이 아니에요. (24자리 16진수여야 함)")
        return

    doc = agent_runs_collection.find_one({"_id": oid})
    if not doc:
        print(f"run_id {run_id} 를 찾을 수 없어요.")
        return

    print("=" * 70)
    print(f"[요청]        {doc.get('request')}")
    print(f"[유형/엔진]   intent={doc.get('intent')}  engine={doc.get('engine')}")
    print(f"[종료 이유]   {doc.get('stopped_by')}")
    print(f"[처리 시간]   {doc.get('elapsed_ms')} ms")
    print(f"[점검 결과]   {suspicious_reasons(doc) or '(없음)'}")
    print()

    print("[최종 답변 (answer_text)]")
    print(doc.get("answer_text") or doc.get("answer") or "(없음)")
    print()

    sources = doc.get("sources") or []
    cited = doc.get("cited_sources") or []
    print(f"[찾은 근거 글 {len(sources)}개 / 실제 인용 {len(cited)}개]")
    for s in sources:
        print(f"   - {s}")
    print()

    failures = doc.get("failures") or []
    if failures:
        print(f"[Agent가 겪은 실패 {len(failures)}건]")
        for f in failures:
            print(f"   - {f}")
        print()

    steps = doc.get("steps") or []
    print(f"[단계별 기록 {len(steps)}개]")
    for i, s in enumerate(steps, 1):
        print(f"  {i}. {json.dumps(s, ensure_ascii=False, default=str)[:400]}")
    print()

    tool_logs = list(tool_logs_collection.find({"run_id": run_id}).sort("created_at", 1))
    print(f"[이 실행이 부른 tool 호출 {len(tool_logs)}건]")
    for t in tool_logs:
        line = f"   - {t.get('tool_name'):18} status={t.get('status'):8} {t.get('processing_time_ms')}ms"
        if t.get("status") == "error":
            line += f"  code={t.get('error_code')}  detail={t.get('error_detail')}"
        print(line)
        args = json.dumps(t.get("arguments"), ensure_ascii=False, default=str)
        print(f"       입력: {args[:300]}")
    print("=" * 70)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("사용법: python show_run.py <run_id>")
        sys.exit(1)
    dump(sys.argv[1])
