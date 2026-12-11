"""AI API에 프롬프트를 보내고 답을 받아 오는 API."""
import os

from flask import Blueprint, jsonify, request
from openai import OpenAI

bp = Blueprint("ai", __name__, url_prefix="/api/ai")

# Gemini도 OpenAI 호환 주소가 있어서 openai 패키지 하나로 둘 다 부른다.
AI_PROVIDERS = {
    "openai": {"api_key": "OPENAI_API_KEY", "base_url": None, "model": "gpt-6-luna"},
    "gemini": {
        "api_key": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.5-flash-lite",
    },
}


def ask_ai(prompt, provider="openai"):
    conf = AI_PROVIDERS[provider]
    client = OpenAI(api_key=os.environ[conf["api_key"]], base_url=conf["base_url"])
    res = client.chat.completions.create(
        model=conf["model"], messages=[{"role": "user", "content": prompt}]
    )
    return res.choices[0].message.content


@bp.post("/ask")
def ai_ask():
    data = request.get_json()
    provider = data.get("provider", "openai")
    if provider not in AI_PROVIDERS:
        return jsonify(error="provider는 openai 또는 gemini입니다"), 400
    return jsonify(provider=provider, answer=ask_ai(data["prompt"], provider))
