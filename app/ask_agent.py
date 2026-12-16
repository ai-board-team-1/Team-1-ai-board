"""화면 없이 터미널에서 에이전트를 시험하는 스크립트입니다.

실행: python app/ask_agent.py "코칭실 예약 어떻게 해?"
글 화면에서 묻는 것처럼 시험하려면 보고 있는 글의 ID를 뒤에 붙입니다.
      python app/ask_agent.py "이 글 요약해줘" 6ae85110a7e57259596b1b77
글쓰기 화면에서 묻는 것처럼 시험하려면 작성 중인 글을 옵션으로 넣습니다. 빈 화면은 --content "" 입니다.
      python app/ask_agent.py "제목과 태그를 추천해줘" --content "코칭실은 어디서 신청하나요?"
답변과 함께 MongoDB agent_logs에 남은 실행 과정을 보여 줍니다.
"""

import argparse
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
    parser = argparse.ArgumentParser(description="터미널에서 에이전트를 시험합니다.")
    parser.add_argument("question", help="질문")
    parser.add_argument("post_id", nargs="?", help="보고 있는 글의 ID")
    parser.add_argument("--title", help="작성 중인 글의 제목")
    parser.add_argument("--content", help="작성 중인 글의 본문")
    parser.add_argument("--tags", help="작성 중인 글의 태그 (쉼표로 구분)")
    args = parser.parse_args()

    post = find_post(args.post_id) if args.post_id else None
    if args.post_id and post is None:
        sys.exit("보고 있는 글을 찾을 수 없습니다.")
    # 작성 중인 글 옵션을 하나라도 쓰면 글쓰기 화면으로 봅니다. 빈 글자("")도 쓴 것입니다.
    draft = {"title": args.title, "content": args.content, "tags": args.tags}
    if all(value is None for value in draft.values()):
        draft = None
    else:
        draft = {field: value or "" for field, value in draft.items()} | {"post_id": ""}
    try:
        result = run_agent(args.question, post, draft)
    except Exception:
        print_log()
        sys.exit("에이전트가 답하지 못했습니다.")
    print_log()
    print("[요청 유형]", result["request_type"])
    print("[사용한 도구]", ", ".join(result["used_tools"]) or "없음")
    print("[답변]", result["answer"])
    print("[출처]", ", ".join(source["title"] for source in result["sources"]) or "없음")
