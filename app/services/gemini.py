from google import genai

# 잠깐 생긴 문제(시간 초과, 서버 오류)만 다시 시도합니다.
# 429(호출 한도 초과)는 뺍니다. SDK는 서버가 알려 준 시간만큼 기다렸다가 다시 시도하는데,
# 하루 한도를 넘으면 그 시간이 수십 분이라 답변이 멈춘 것처럼 보입니다. 바로 실패해야 안내 문구를 보여 줄 수 있습니다.
RETRY_CODES = [408, 500, 502, 503, 504]


def make_client(timeout):
    # 답변을 만들 때 쓰는 Gemini 클라이언트입니다. timeout은 한 번에 기다릴 최대 시간(밀리초)입니다.
    # 키는 환경 변수 GEMINI_API_KEY에서 찾습니다.
    return genai.Client(http_options={"timeout": timeout, "retry_options": {"http_status_codes": RETRY_CODES}})
