from flask import Flask, jsonify, request

from db import db
from services.agent import run_agent
from services.ai import ask_ai, inspect_question
from services.posts import comment_to_json, find_comments, find_post, to_json, to_object_id
from services.rag import delete_post_chunks, index_posts

# static_folder="static": app/static 폴더의 파일을 그대로 브라우저에 보냅니다.
# static_url_path="": /index.html 처럼 주소 앞에 /static 없이 접근합니다.
app = Flask(__name__, static_folder="static", static_url_path="")

NOT_FOUND = "게시글을 찾을 수 없습니다."
PAGE_SIZE = 10  # 목록 한 페이지에 보여줄 글 개수


@app.route("/")
def home():
    # 홈페이지 주소(/)로 오면 static/index.html을 보냅니다.
    return app.send_static_file("index.html")


def read_text_fields(data, fields):
    # 필요한 값을 꺼냅니다. 빈 값이나 문자열이 아닌 값이 하나라도 있으면 None을 돌려줍니다.
    result = {}
    for field in fields:
        value = data.get(field) if isinstance(data, dict) else None
        if not isinstance(value, str) or not value.strip():
            return None
        result[field] = value.strip()
    return result


def read_post_input():
    # 글쓰기와 수정이 함께 쓰는 입력 검사입니다. (post, 오류 메시지)를 돌려줍니다.
    data = request.get_json()
    post = read_text_fields(data, ("title", "content", "author"))
    if post is None:
        return None, "제목, 내용, 작성자를 모두 입력해 주세요."

    # 태그는 선택 입력입니다. 앞뒤 공백과 빈 태그를 없앱니다.
    tags = data.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        return None, "태그는 문자열 목록이어야 합니다."
    post["tags"] = [tag.strip() for tag in tags if tag.strip()]
    return post, None


def read_draft(data):
    # 글쓰기 화면에 쓰고 있는 글을 꺼냅니다. 아직 다 쓰지 않았을 수 있어 빈 값도 받습니다.
    # 글쓰기 화면이 아니면 None입니다. 모양이 틀리면 ValueError를 던집니다.
    draft = data.get("draft")
    if draft is None:
        return None
    if not isinstance(draft, dict):
        raise ValueError
    values = {field: draft.get(field) or "" for field in ("title", "content", "tags", "post_id")}
    if not all(isinstance(value, str) for value in values.values()):
        raise ValueError
    return {field: value.strip() for field, value in values.items()}


def update_index(post_id):
    # 글이나 댓글이 바뀌면 MongoDB의 글을 다시 읽어 Chroma를 맞춥니다. 글이 없으면 청크를 지웁니다.
    # 실패해도 게시판 기능은 성공으로 두고 서버 터미널에만 남깁니다. 빠진 글은 python app/index.py로 채웁니다.
    try:
        post = db.posts.find_one({"_id": post_id})
        if post is None:
            delete_post_chunks(post_id)
        else:
            index_posts([post])
    except Exception:
        app.logger.exception("검색 색인 갱신 실패")


@app.route("/api/posts")
def list_posts():
    # /api/posts?page=2 처럼 요청합니다. 최신 글부터 한 페이지만큼만 가져옵니다.
    total = db.posts.count_documents({})
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)  # 나머지가 있으면 올림합니다.

    # 숫자가 아니면 1페이지, 범위를 벗어나면 가장 가까운 페이지를 보여줍니다.
    page = request.args.get("page", 1, type=int)
    page = min(max(page, 1), total_pages)

    posts = db.posts.find().sort("_id", -1).skip((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    return jsonify({
        "posts": [to_json(post) for post in posts],
        "page": page,
        "total_pages": total_pages,
    })


@app.route("/api/posts/<post_id>")
def get_post(post_id):
    post = find_post(post_id)
    if post is None:
        return jsonify({"error": NOT_FOUND}), 404
    return jsonify(post)


@app.route("/api/posts", methods=["POST"])
def create_post():
    post, error = read_post_input()
    if error:
        return jsonify({"error": error}), 400
    db.posts.insert_one(post)  # 저장하면 post에 _id가 추가됩니다.
    update_index(post["_id"])
    return jsonify(to_json(post)), 201


@app.route("/api/posts/<post_id>", methods=["PUT"])
def update_post(post_id):
    post, error = read_post_input()
    if error:
        return jsonify({"error": error}), 400
    result = db.posts.update_one({"_id": to_object_id(post_id)}, {"$set": post})
    if result.matched_count == 0:
        return jsonify({"error": NOT_FOUND}), 404
    update_index(to_object_id(post_id))
    return get_post(post_id)


@app.route("/api/posts/<post_id>", methods=["DELETE"])
def delete_post(post_id):
    result = db.posts.delete_one({"_id": to_object_id(post_id)})
    if result.deleted_count == 0:
        return jsonify({"error": NOT_FOUND}), 404
    db.comments.delete_many({"post_id": to_object_id(post_id)})  # 글에 달린 댓글도 함께 지웁니다.
    update_index(to_object_id(post_id))
    return "", 204  # 204: 성공했고 돌려줄 내용이 없다는 뜻입니다.


@app.route("/api/posts/<post_id>/comments")
def list_comments(post_id):
    comments = find_comments(post_id)  # 먼저 쓴 것부터 옵니다.
    if comments is None:
        return jsonify({"error": NOT_FOUND}), 404
    return jsonify(comments)


@app.route("/api/posts/<post_id>/comments", methods=["POST"])
def create_comment(post_id):
    comment = read_text_fields(request.get_json(), ("author", "content"))
    if comment is None:
        return jsonify({"error": "작성자와 내용을 모두 입력해 주세요."}), 400
    post = db.posts.find_one({"_id": to_object_id(post_id)})
    if post is None:
        return jsonify({"error": NOT_FOUND}), 404
    comment["post_id"] = post["_id"]
    db.comments.insert_one(comment)
    update_index(post["_id"])  # 댓글도 청크에 들어가므로 글을 다시 색인합니다.
    return jsonify(comment_to_json(comment)), 201


@app.route("/api/comments/<comment_id>", methods=["DELETE"])
def delete_comment(comment_id):
    # 어느 글의 댓글인지 알아야 그 글을 다시 색인할 수 있어서, 지우면서 댓글 내용을 돌려받습니다.
    comment = db.comments.find_one_and_delete({"_id": to_object_id(comment_id)})
    if comment is None:
        return jsonify({"error": "댓글을 찾을 수 없습니다."}), 404
    update_index(comment["post_id"])
    return "", 204


@app.route("/api/ask", methods=["POST"])
def ask():
    data = read_text_fields(request.get_json(), ("question",))
    if data is None:
        return jsonify({"error": "질문을 입력해 주세요."}), 400
    try:
        reply = ask_ai(data["question"])  # {"answer": 답변, "sources": 참고한 글 목록}
    except Exception as error:
        return gemini_error(error)
    return jsonify(reply)


@app.route("/api/agent", methods=["POST"])
def agent():
    # 채팅창이 씁니다. /api/ask는 항상 검색 한 번으로 답하고, 여기서는 에이전트가 도구를 골라 답합니다.
    data = read_text_fields(request.get_json(), ("question",))
    if data is None:
        return jsonify({"error": "질문을 입력해 주세요."}), 400
    # 글 화면에서 물으면 보고 있는 글의 post_id도 옵니다. "이 글 요약해줘"의 "이 글"을 알기 위해서입니다.
    post_id = request.get_json().get("post_id")
    post = find_post(post_id) if post_id else None
    if post_id and post is None:
        return jsonify({"error": NOT_FOUND}), 404
    try:
        draft = read_draft(request.get_json())
    except ValueError:
        return jsonify({"error": "작성 중인 글의 형식이 올바르지 않습니다."}), 400
    try:
        # {"request_type": 요청 유형, "answer": 답변, "sources": 참고한 글 목록, "used_tools": 사용한 도구 이름 목록}
        reply = run_agent(data["question"], post, draft)
    except Exception as error:
        return gemini_error(error)
    return jsonify(reply)


@app.route("/api/inspect", methods=["POST"])
def inspect():
    # 확인 페이지(inspect.html)용입니다. 검색한 청크 count개와 Gemini가 그중 무엇을 썼는지 돌려줍니다.
    data = read_text_fields(request.get_json(), ("question",))
    if data is None:
        return jsonify({"error": "질문을 입력해 주세요."}), 400
    count = request.get_json().get("count", 5)
    if not isinstance(count, int) or not 1 <= count <= 10:
        return jsonify({"error": "청크 개수는 1부터 10까지입니다."}), 400
    # 검색 옵션입니다. rewrite는 Gemini로 질문 다듬기, strip은 흔한 단어 빼기입니다.
    options = {name: request.get_json().get(name, False) for name in ("rewrite", "strip")}
    if not all(isinstance(value, bool) for value in options.values()):
        return jsonify({"error": "검색 옵션은 true나 false로 보내 주세요."}), 400
    try:
        return jsonify(inspect_question(data["question"], count, **options))
    except Exception as error:
        return gemini_error(error)


def gemini_error(error):
    # 키 오류, 한도 초과, 네트워크 문제 등입니다. 자세한 내용은 서버 터미널에만 남깁니다.
    app.logger.exception("Gemini 호출 실패")
    # 답변 생성 오류는 status_code에, 임베딩 오류는 code에 번호가 있습니다. 429는 호출 한도를 넘었다는 뜻입니다.
    if 429 in (getattr(error, "status_code", None), getattr(error, "code", None)):
        return jsonify({"error": "질문이 많아 잠시 쉬고 있어요. 조금 뒤에 다시 물어봐 주세요."}), 429
    return jsonify({"error": "지금은 답변할 수 없습니다. 잠시 후 다시 시도해 주세요."}), 502


if __name__ == "__main__":
    app.run(debug=True, port=5001)  # 5000번은 macOS의 AirPlay 수신 기능이 쓰고 있어서 피합니다.
