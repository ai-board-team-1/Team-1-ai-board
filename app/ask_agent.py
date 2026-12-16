"""화면 없이 터미널에서 에이전트를 시험하는 스크립트입니다.

실행: python app/ask_agent.py "코칭실 예약 어떻게 해?"
글 화면에서 묻는 것처럼 시험하려면 보고 있는 글의 ID를 뒤에 붙입니다.
      python app/ask_agent.py "이 글 요약해줘" 6ae85110a7e57259596b1b77
답변과 함께 MongoDB agent_logs에 남은 실행 과정을 보여 줍니다.
"""

import sys

from db import db
from services.agent import run_agent
from services.posts import find_post


def print_log():
    record = db.agent_logs.find_one(sort=[("_id", -1)])  # 방금 저장한 로그
    for step in record["steps"]:
        print(f"[{step['step']}] {step['tool']} {step['arguments']} -> {step['status']} ({step['ms']}ms)")
        if step["status"] != "ok":
            print("    ", step["result"])
    print(f"[끝] {record['stop_reason']} ({record['ms']}ms, Gemini {record['gemini_ms']})", record.get("error", ""))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit('사용법: python app/ask_agent.py "질문" [보고 있는 글 ID]')
    post = find_post(sys.argv[2]) if len(sys.argv) == 3 else None
    if len(sys.argv) == 3 and post is None:
        sys.exit("보고 있는 글을 찾을 수 없습니다.")
    try:
        result = run_agent(sys.argv[1], post)
    except Exception:
        print_log()
        sys.exit("에이전트가 답하지 못했습니다.")
    print_log()
    print("[요청 유형]", result["request_type"])
    print("[사용한 도구]", ", ".join(result["used_tools"]) or "없음")
    print("[답변]", result["answer"])
    print("[출처]", ", ".join(source["title"] for source in result["sources"]) or "없음")
