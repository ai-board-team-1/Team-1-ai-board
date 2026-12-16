import re
from datetime import datetime, time, timedelta

from bson import ObjectId

from db import db

SEARCH_LIMIT = 20  # 조건 검색이 한 번에 돌려줄 최대 글 개수


def to_json(post):
    # MongoDB의 _id(ObjectId)에는 생성 시각이 들어 있어서 작성일로 사용합니다.
    # _id는 JSON으로 바꿀 수 없는 타입이라 문자열로 바꿉니다.
    return {
        **post,
        "_id": str(post["_id"]),
        "tags": post.get("tags", []),
        "created_at": post["_id"].generation_time.isoformat(),
    }


def comment_to_json(comment):
    return {
        "_id": str(comment["_id"]),
        "post_id": str(comment["post_id"]),
        "author": comment["author"],
        "content": comment["content"],
        "created_at": comment["_id"].generation_time.isoformat(),
    }


def to_object_id(post_id):
    # 형식이 잘못된 id는 None으로 바꿉니다. _id가 None인 글은 없으므로 "없는 글"로 처리됩니다.
    return ObjectId(post_id) if ObjectId.is_valid(post_id) else None


def find_post(post_id):
    # 글 하나를 돌려줍니다. 없으면 None입니다.
    post = db.posts.find_one({"_id": to_object_id(post_id)})
    return None if post is None else to_json(post)


def find_comments(post_id):
    # 글의 댓글을 먼저 쓴 것부터 돌려줍니다. 글이 없으면 None입니다.
    post = db.posts.find_one({"_id": to_object_id(post_id)}, {"_id": 1})
    if post is None:
        return None
    comments = db.comments.find({"post_id": post["_id"]}).sort("_id", 1)
    return [comment_to_json(comment) for comment in comments]


def get_post(post_id):
    # 글 하나와 그 글의 댓글을 함께 돌려줍니다. 글이 없으면 None입니다.
    post = find_post(post_id)
    if post is None:
        return None
    return {**post, "comments": find_comments(post_id)}


def local_midnight(day):
    # 날짜를 이 컴퓨터 시간대의 0시로 바꿉니다. seed.py와 rag.py도 작성 시각을 이 시간대로 다룹니다.
    return datetime.combine(day, time.min).astimezone()


def search_posts(keyword=None, tags=None, start=None, end=None, limit=SEARCH_LIMIT):
    # 조건에 맞는 글을 최신 글부터 돌려줍니다. 준 조건만 쓰고, 여러 조건을 주면 모두 맞아야 합니다.
    # 뜻으로 찾는 검색은 rag.search_posts이고, 이 함수는 글자와 태그, 날짜가 정확히 맞는 글만 찾습니다.
    # keyword: 제목이나 본문에 들어 있는 글자. 대소문자는 구분하지 않습니다.
    # tags: 태그 목록. 글이 이 태그를 모두 가지고 있어야 합니다.
    # start, end: date. 이 날짜(둘 다 포함) 사이에 쓴 글만 찾습니다.
    query = {}
    if keyword:
        pattern = {"$regex": re.escape(keyword), "$options": "i"}  # escape: "C++"의 +를 글자 그대로 찾습니다.
        query["$or"] = [{"title": pattern}, {"content": pattern}]
    if tags:
        query["tags"] = {"$all": tags}
    # 작성 시각은 _id에 들어 있으므로 그 시각으로 만든 ObjectId와 크기를 비교합니다.
    if start or end:
        query["_id"] = {}
    if start:
        query["_id"]["$gte"] = ObjectId.from_datetime(local_midnight(start))
    if end:
        query["_id"]["$lt"] = ObjectId.from_datetime(local_midnight(end + timedelta(days=1)))

    posts = db.posts.find(query).sort("_id", -1).limit(limit)
    return [to_json(post) for post in posts]


def list_tags():
    # 게시판에서 쓰는 태그와 그 태그를 단 글 수를 많이 쓴 것부터 돌려줍니다. 글 수가 같으면 이름 순서입니다.
    rows = db.posts.aggregate([
        {"$unwind": "$tags"},  # 태그가 3개인 글을 태그 하나씩 가진 3줄로 나눕니다.
        {"$group": {"_id": "$tags", "count": {"$sum": 1}}},
        {"$sort": {"count": -1, "_id": 1}},
    ])
    return [{"tag": row["_id"], "count": row["count"]} for row in rows]


def most_commented_posts(limit=5):
    # 댓글이 많은 글부터 limit개를 comment_count와 함께 돌려줍니다. 댓글 수가 같으면 최신 글이 먼저입니다.
    # 댓글이 없는 글은 나오지 않습니다.
    rows = db.comments.aggregate([
        {"$group": {"_id": "$post_id", "comment_count": {"$sum": 1}}},
        {"$sort": {"comment_count": -1, "_id": -1}},
        {"$lookup": {"from": "posts", "localField": "_id", "foreignField": "_id", "as": "post"}},
        {"$unwind": "$post"},  # 글이 지워지고 댓글만 남은 경우는 여기서 빠집니다.
        {"$limit": limit},
    ])
    return [{**to_json(row["post"]), "comment_count": row["comment_count"]} for row in rows]
