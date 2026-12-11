import os
from datetime import datetime
# MongoDB 컬렉션 가져오기
from database import posts_collection
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from bson import ObjectId
from bson.errors import InvalidId
from google import genai

# api 호출 관리하기 위한 환경변수를 사용하겠다. 
load_dotenv()
# flask 앱 객체를 생성한다.
app = Flask(__name__)
# google 공식 python sdk인 Google-genai를 사용해서 gemeni api와 통신한다. 
# sdk가 Http 요청 구성, 전송 및 응답 처리를 대신 수행한다. 
client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)
# flask 서버에 들어오는 http 요청을 처리하는 라우트 함수 
@app.route("/")
def home():
    # 문자열을 http 응답으로 반환한다. 
    return "안녕하세요! AI 게시판 서버가 살아 있어요 🌱"

@app.route("/api/ai/hello")
def ai_hello():
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL"),
        contents="게시판에 처음 온 사용자에게 건넬 짧은 환영 인사를 한 문장으로 해줘.",
    )
    # Gemeni api에서 응답받은 데이터를 json 형태로 반환하여 http 응답으로 반환한다.  
    return jsonify({
        "answer": response.text,
        "total_tokens": response.usage_metadata.total_token_count,
    })

# 게시글 목록 조회
@app.route("/api/posts", methods=["GET"])
def get_posts():
    posts = list(
        posts_collection.find().sort("created_at", -1)
    )
    for post in posts:
        post["id"] = str(post.pop("_id"))
        post.pop("_seed_key", None)

        if isinstance(post.get("created_at"), datetime):
            post["created_at"] = post["created_at"].isoformat()
    return jsonify({"posts": posts}), 200

# 게시글 작성
@app.route("/api/posts", methods=["POST"])
def create_post():
    pass
# 게시글 상세 조회
@app.route("/api/posts/<post_id>", methods=["GET"])
def get_post(post_id):
    pass

# comments 댓글 작성
@app.route("/api/posts/<post_id>/comments", methods=["POST"])
def create_comments(post_id):
    pass

# flask 앱 객체를 생성한다. 
if __name__ == "__main__":
    app.run(debug=True, port=5000)
