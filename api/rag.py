"""게시판 글을 근거로 답하는 RAG API."""
import json

from flask import Blueprint, jsonify, request
from openai import OpenAIError

import rag
from api.ai import AI_PROVIDERS, chat
from db import db
from prompts import NO_HIT_SYSTEM, RAG_SYSTEM

bp = Blueprint("rag", __name__, url_prefix="/api/rag")

KIND_LABEL = {"body": "본문", "comment": "댓글"}


def build_context(hits, titles):
    """조각마다 글 번호·제목·종류 머리를 달아 참고 게시글 블록으로 만든다."""
    parts = [
        f"[게시글 #{h['post_id']} | {titles[h['post_id']]} | {KIND_LABEL[h['kind']]}]\n{h['text']}"
        for h in hits
    ]
    return "<참고 게시글>\n" + "\n\n".join(parts) + "\n</참고 게시글>"


@bp.post("/ask")
def ask():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    question = data.get("question")
    if not isinstance(question, str) or not question.strip():
        return jsonify(error="question이 비어 있습니다"), 400
    provider = data.get("provider", "openai")
    if not isinstance(provider, str) or provider not in AI_PROVIDERS:
        return jsonify(error="provider는 openai 또는 gemini입니다"), 400
    history = data.get("history", [])
    if not isinstance(history, list) or not all(
        isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        for m in history
    ):
        return jsonify(error="history 형식이 틀렸습니다"), 400

    try:
        result, _ = ask_rag(question, provider, history)
    except OpenAIError:
        return jsonify(error="AI 응답을 받지 못했습니다"), 502
    return jsonify(result)


def ask_rag(question, provider="openai", history=()):
    """검색한 조각을 근거로 한 번 답한다. Agent의 board_qa도 이 함수를 쓴다. (답, 검색어)를 돌려준다."""
    # 이어지는 질문("그 글 댓글은?")도 검색되도록 직전 사용자 질문을 붙인다
    prev = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    query = (prev + "\n" + question).strip()
    hits = rag.retrieve(query)
    recent = [{"role": m["role"], "content": m["content"]} for m in history[-6:]]
    if not hits:
        messages = [{"role": "system", "content": NO_HIT_SYSTEM}] + recent + [{"role": "user", "content": question}]
        return {"answer": chat(messages, provider), "sources": [], "grounded": False}, query

    ids = list(dict.fromkeys(h["post_id"] for h in hits))
    titles = {p["_id"]: p["title"] for p in db.posts.find({"_id": {"$in": ids}}, {"title": 1})}
    context = build_context(hits, titles)
    messages = (
        [{"role": "system", "content": RAG_SYSTEM}]
        + recent
        + [{"role": "user", "content": context + "\n\n질문: " + question}]
    )
    content = chat(messages, provider, json_mode=True)

    try:
        result = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        result = None
    if not isinstance(result, dict) or not isinstance(result.get("answer"), str):
        return {"answer": content, "sources": [], "grounded": False}, query

    used = set(result.get("used_ids") or [])
    sources = [{"id": i, "title": titles[i]} for i in ids if i in used]
    return {"answer": result["answer"], "sources": sources, "grounded": bool(sources)}, query
