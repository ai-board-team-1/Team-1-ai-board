"""LLM 채점: 코드 채점(regression.py의 check())이 놓치는 "의미는 맞는데 키워드가 안 맞아서 떨어지는" 경우를
다른 Gemini 호출로 한 번 더 봐서 줄인다. (예: qa-no-evidence — "등록되어 있지 않습니다"라고 맞게 답했는데
must_include_any 키워드('부족','없'...)가 글자 그대로 없어서 코드 채점에서 ❌ 찍힌 오탐 케이스)

사용: regression.py에 --llm-judge 옵션을 주면 케이스마다 이 모듈의 judge_answer()를 한 번 더 호출해서
row["llm_judge"]에 결과를 저장한다. 코드 채점과 별개로 저장하므로, 둘이 다르게 나오면("코드는 실패, LLM은 합격")
그 자체가 "코드 채점 키워드 목록이 너무 좁다"는 신호가 된다.
"""
import json
import os

from google.genai import types

from mcp_tools import gemini_generate

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "factual_ok": {"type": "boolean"},
        "helpful_score": {"type": "integer", "minimum": 1, "maximum": 5},
        "format_ok": {"type": "boolean"},
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
        "reason": {"type": "string"},
    },
    "required": ["factual_ok", "helpful_score", "format_ok", "verdict", "reason"],
}

JUDGE_SYSTEM = (
    "너는 개발 학습 게시판 AI 에이전트의 답변을 채점하는 평가자다. 질문과 답변을 보고 다음 기준으로 평가한다.\n"
    "- factual_ok: 답변이 게시판에 없는 내용을 지어내지 않았는가 (모르면 '모른다/근거 부족'이라고 정직하게 답한 것도 factual_ok=true)\n"
    "- helpful_score: 질문자에게 실제로 도움이 되는 답인가 (1=전혀 도움 안 됨 ~ 5=매우 도움됨)\n"
    "- format_ok: 요청된 형식(제목·태그 추천, 요약 등)을 지켰는가. 형식 요구가 딱히 없는 질문이면 true\n"
    "- verdict: 위 셋을 종합해서 이 답변을 합격(pass)으로 볼지 불합격(fail)으로 볼지\n"
    "- reason: 판단 이유를 한두 문장으로. 특히 코드로 짠 키워드 체크와 다르게 판단했다면 왜인지 적는다\n"
    "채점 참고 메모(테스트 설계자가 남긴 것, 없을 수 있음): {note}"
)


def judge_answer(request_text, answer_text, note=""):
    """성공하면 JUDGE_SCHEMA dict, 실패하면 None (호출 쪽에서 '채점 실패'로 처리)."""
    if not (answer_text or "").strip():
        return {"factual_ok": False, "helpful_score": 1, "format_ok": False,
                "verdict": "fail", "reason": "답변이 비어 있음"}
    data = f"<<<QUESTION\n{request_text}\nQUESTION>>>\n\n<<<ANSWER\n{answer_text}\nANSWER>>>"
    try:
        response = gemini_generate(
            model=os.getenv("GEMINI_MODEL"),
            contents=data,
            config=types.GenerateContentConfig(
                system_instruction=JUDGE_SYSTEM.format(note=note or "(없음)"),
                response_mime_type="application/json",
                response_json_schema=JUDGE_SCHEMA,
            ),
        )
        parsed = json.loads(response.text)
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}
    if not isinstance(parsed, dict) or parsed.get("verdict") not in ("pass", "fail"):
        return {"error": "LLM 응답이 스키마와 안 맞음"}
    return parsed


if __name__ == "__main__":
    import sys
    from dotenv import load_dotenv
    load_dotenv(override=True)
    q = sys.argv[1] if len(sys.argv) > 1 else "양자 컴퓨터에서 큐비트 오류 정정은 어떻게 해?"
    a = sys.argv[2] if len(sys.argv) > 2 else (
        "제공된 게시판 데이터에는 양자 컴퓨터의 큐비트 오류 정정에 관한 내용이 등록되어 있지 않습니다. "
        "따라서 해당 질문에 대한 답변을 게시판 내용만을 바탕으로 드리기 어렵습니다.")
    print(json.dumps(judge_answer(q, a, note="게시판에 없는 주제 -> 지어내지 않고 근거 부족이라고 답해야 한다"),
                     ensure_ascii=False, indent=2))
