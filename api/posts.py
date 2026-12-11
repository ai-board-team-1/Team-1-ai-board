"""게시글과 댓글 API."""
from datetime import datetime

from flask import Blueprint, jsonify, request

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


@bp.get("/<post_id>")
def get_post(post_id):
    post = db.posts.find_one({"_id": post_id})
    if post is None:
        return jsonify(error="게시글이 없습니다"), 404
    return jsonify(to_json(post))


@bp.post("")
def create_post():
    data = request.get_json()
    last = db.posts.find_one(sort=[("_id", -1)])
    next_num = int(last["_id"].split("-")[1]) + 1 if last else 1
    post = {
        "_id": f"post-{next_num:03d}",
        "title": data["title"],
        "body": data["body"],
        "author": data["author"],
        "tags": data.get("tags", []),
        "comments": [],
        "created_at": now(),
    }
    db.posts.insert_one(post)
    return jsonify(to_json(post)), 201


@bp.post("/<post_id>/comments")
def add_comment(post_id):
    data = request.get_json()
    comment = {"author": data["author"], "body": data["body"], "created_at": now()}
    result = db.posts.update_one({"_id": post_id}, {"$push": {"comments": comment}})
    if result.matched_count == 0:
        return jsonify(error="게시글이 없습니다"), 404
    return jsonify(comment), 201
