"""게시글과 댓글 API."""
from datetime import datetime

from flask import Blueprint, current_app, jsonify, request
from pymongo import ReturnDocument

from db import db
from rag import index_post

bp = Blueprint("posts", __name__, url_prefix="/api/posts")


def now():
    return datetime.now().isoformat(timespec="seconds")


def to_json(post):
    post["id"] = post.pop("_id")
    return post


def first_blank(data, names):
    """비었거나 문자열이 아닌 첫 칸 이름을 돌려준다. 다 있으면 None."""
    return next((n for n in names if not isinstance(data.get(n), str) or not data[n].strip()), None)


def reindex(post):
    """색인 실패는 글 저장을 되돌리지 않고 서버 로그만 남긴다. 다음 build_index.py에서 색인된다."""
    try:
        index_post(post)
    except Exception:
        current_app.logger.exception("게시글 %s 색인 실패", post["_id"])


@bp.get("")
def list_posts():
    posts = db.posts.find({}, {"body": 0, "comments": 0}).sort("created_at", -1)
    return jsonify([to_json(p) for p in posts])


@bp.get("/<int:post_id>")
def get_post(post_id):
    post = db.posts.find_one({"_id": post_id})
    if post is None:
        return jsonify(error="게시글이 없습니다"), 404
    return jsonify(to_json(post))


@bp.post("")
def create_post():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    blank = first_blank(data, ["title", "body", "author"])
    if blank:
        return jsonify(error=f"{blank}이 비어 있습니다"), 400
    tags = data.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        return jsonify(error="tags는 문자열 리스트입니다"), 400
    # 다음 번호는 counters 문서에서 $inc로 받는다. 가장 큰 번호 + 1로 고르면 동시에 쓸 때 번호가 겹친다
    counter = db.counters.find_one_and_update(
        {"_id": "posts"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )
    post = {
        "_id": counter["seq"],
        "title": data["title"],
        "body": data["body"],
        "author": data["author"],
        "tags": tags,
        "comments": [],
        "created_at": now(),
    }
    db.posts.insert_one(post)
    reindex(post)  # to_json이 _id를 없애므로 그 전에 부른다
    return jsonify(to_json(post)), 201


@bp.post("/<int:post_id>/comments")
def add_comment(post_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    blank = first_blank(data, ["author", "body"])
    if blank:
        return jsonify(error=f"{blank}이 비어 있습니다"), 400
    comment = {"author": data["author"], "body": data["body"], "created_at": now()}
    result = db.posts.update_one({"_id": post_id}, {"$push": {"comments": comment}})
    if result.matched_count == 0:
        return jsonify(error="게시글이 없습니다"), 404
    reindex(db.posts.find_one({"_id": post_id}))
    return jsonify(comment), 201
