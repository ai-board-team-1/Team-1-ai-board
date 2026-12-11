"""게시글과 댓글 API."""
from datetime import datetime

from flask import Blueprint, jsonify, request
from pymongo import ReturnDocument

from db import db

bp = Blueprint("posts", __name__, url_prefix="/api/posts")


def now():
    return datetime.now().isoformat(timespec="seconds")


def to_json(post):
    post["id"] = post.pop("_id")
    return post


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
    data = request.get_json()
    # 다음 번호는 counters 문서에서 $inc로 받는다. 가장 큰 번호 + 1로 고르면 동시에 쓸 때 번호가 겹친다
    counter = db.counters.find_one_and_update(
        {"_id": "posts"}, {"$inc": {"seq": 1}}, upsert=True, return_document=ReturnDocument.AFTER
    )
    post = {
        "_id": counter["seq"],
        "title": data["title"],
        "body": data["body"],
        "author": data["author"],
        "tags": data.get("tags", []),
        "comments": [],
        "created_at": now(),
    }
    db.posts.insert_one(post)
    return jsonify(to_json(post)), 201


@bp.post("/<int:post_id>/comments")
def add_comment(post_id):
    data = request.get_json()
    comment = {"author": data["author"], "body": data["body"], "created_at": now()}
    result = db.posts.update_one({"_id": post_id}, {"$push": {"comments": comment}})
    if result.matched_count == 0:
        return jsonify(error="게시글이 없습니다"), 404
    return jsonify(comment), 201
