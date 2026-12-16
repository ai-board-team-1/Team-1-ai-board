"""Arize Phoenix(로컬) 트레이싱 연결 — PHOENIX_ENABLED=1 일 때만 켜진다.

무엇이 보이나
  - Gemini 호출(google-genai): 프롬프트, 응답, 토큰 수, 걸린 시간
  - 임베딩 호출(KURE, openai SDK로 호출): 입력, 실패 시 예외·상태 코드
  → tool_logs의 EMBEDDING_ERROR가 "왜" 났는지 Phoenix 화면에서 바로 확인할 수 있다.

준비 (한 번만)
  pip install arize-phoenix arize-phoenix-otel \
      openinference-instrumentation-google-genai openinference-instrumentation-openai
실행
  터미널 1: phoenix serve                      → http://localhost:6006
  터미널 2: PHOENIX_ENABLED=1 python app.py

Langfuse(@observe)도 OpenTelemetry를 쓰므로 서로 섞이지 않도록
전역 tracer provider는 건드리지 않고, Phoenix 전용 provider를 계측기에만 넘긴다.
"""
import os
import sys

_done = False


def setup():
    global _done
    if _done or os.getenv("PHOENIX_ENABLED") != "1":
        return
    _done = True
    try:
        from phoenix.otel import register
        from openinference.instrumentation.google_genai import GoogleGenAIInstrumentor
        from openinference.instrumentation.openai import OpenAIInstrumentor
    except ImportError as exc:
        print(f"[phoenix] 패키지가 없어 트레이싱을 건너뜁니다: {exc}", file=sys.stderr)
        return
    try:
        provider = register(
            project_name=os.getenv("PHOENIX_PROJECT", "ai-board"),
            endpoint=os.getenv("PHOENIX_ENDPOINT", "http://localhost:6006/v1/traces"),
            set_global_tracer_provider=False,
            batch=True,
        )
        GoogleGenAIInstrumentor().instrument(tracer_provider=provider)
        OpenAIInstrumentor().instrument(tracer_provider=provider)
    except Exception as exc:  # 트레이싱 문제로 앱이 죽으면 안 된다
        print(f"[phoenix] 트레이싱 설정 실패, 건너뜁니다: {type(exc).__name__}: {exc}", file=sys.stderr)
        return
    print("[phoenix] 트레이싱 켜짐 → http://localhost:6006", file=sys.stderr)
