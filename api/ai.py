"""AI API에 프롬프트를 보내고 답을 받아 오는 API."""
import os

from flask import Blueprint, jsonify, request
from openai import OpenAI

from db import db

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


def summary_prompt(post):
    comments = "\n".join(f"{c['author']}: {c['body']}" for c in post["comments"])
    return (
        f"제목: {post['title']}\n"
        f"본문: {post['body']}\n"
        f"댓글:\n{comments}\n\n"
        "본문 요지와 댓글 토론 흐름을 한국어 3~5줄로 요약하라."
    )


@bp.post("/ask")
def ai_ask():
    data = request.get_json()
    provider = data.get("provider", "openai")
    if provider not in AI_PROVIDERS:
        return jsonify(error="provider는 openai 또는 gemini입니다"), 400
    return jsonify(provider=provider, answer=ask_ai(data["prompt"], provider))


@bp.post("/summary")
def ai_summary():
    data = request.get_json()
    provider = data.get("provider", "openai")
    if provider not in AI_PROVIDERS:
        return jsonify(error="provider는 openai 또는 gemini입니다"), 400
    post = db.posts.find_one({"_id": data["post_id"]})
    if post is None:
        return jsonify(error="게시글이 없습니다"), 404
    return jsonify(provider=provider, summary=ask_ai(summary_prompt(post), provider))
