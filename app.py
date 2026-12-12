import os
from datetime import datetime, timezone
# MongoDB 컬렉션 가져오기
from database import posts_collection
from dotenv import load_dotenv
from flask import Flask, jsonify, request, render_template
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
# 게시글 작성 화면
@app.route("/create")
def create_page():
    return render_template("create.html")

# 게시글 상세 화면
@app.route("/posts/<post_id>")
def detail_page(post_id):
    return render_template("detail.html")

# flask 서버에 들어오는 http 요청을 처리하는 라우트 함수 
# 게시글 목록 화면
@app.route("/")
def home():
    return render_template("index.html")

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
    # posts 컬렉션에서 전체 게시글(document)을 조회하고 작성일 기준 최신순으로 정렬하여 리스트로 변환 
    posts = list(
        posts_collection.find().sort("created_at", -1)
    )
    # 전체 게시글(document)을 하나씩 조회힌다.  
    for post in posts:
        # mongodb가 각 게시물(document)에 부여한 고유 식별자 _Id를 제거하면서 가져와 문자열로 변환한 뒤, Id 키에 저장한다. 
        post["id"] = str(post.pop("_id"))
        # 각 게시글을 담고 잇는 python dict에서 _seed_key 와 해당 값을 제거
        post.pop("_seed_key", None)
        # datetime 객체를 ISO 8601 날짜와 시간을 표현하는 국제 표준 형식으로 변환
        # created_at의 자료형이 datetime인지 확인하고, 맞으면
        if isinstance(post.get("created_at"), datetime):
            # isformat()으로 문자열로 변환하고 변환한 문자열을 다시 created_at에 저장한다. 
            post["created_at"] = post["created_at"].isoformat()
    # 게시글 목록을 json 형식으로 반환
    return jsonify({"posts": posts}), 200

# 게시글 작성
@app.route("/api/posts", methods=["POST"])
def create_post():
    # 클라이언트가 보낸 JSON 데이터를 Python 딕셔너리로 변환
    data = request.get_json()
    # 요청 데이터가 딕셔너리인지 확인
    if not isinstance(data, dict):
        return jsonify({"error": "잘못된 요청 데이터입니다."}), 400
    # 필수 항목 검증: 제목이 문자열인지, 비어 있거나 공백만 입력되지는 않았는지 확인
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        return jsonify({"error": "제목은 필수입니다."}), 400
    # 필수 항목 검증: 본문이 문자열인지, 비어 있거나 공백만 입력되지는 않았는지 확인
    if not isinstance(data.get("body"), str) or not data["body"].strip():
        return jsonify({"error": "본문은 필수입니다."}), 400
    # 선택 항목 검증: 작성자가 전달된 경우 문자열인지 확인
    if "author" in data and (
        not isinstance(data["author"], str)
        or not data["author"].strip()
    ):
        return jsonify({"error": "작성자는 문자열이어야 합니다."}), 400
    # 선택 항목 검증: 태그가 전달된 경우 리스트인지 확인하고, 모든 요소가 문자열인지 확인
    if "tags" in data and (
        not isinstance(data["tags"], list)
        or not all(isinstance(tag, str) for tag in data["tags"])
    ):
        return jsonify({"error": "태그는 문자열 리스트여야 합니다."}), 400
    # 검증한 Data에서 필요한 값을 가져오고, 서버에서 관리하는 필드도 추가함. 
    post = {
        "title": data["title"].strip(),
        "body": data["body"].strip(),
        "author": data.get("author", "anonymous").strip(),
        # tag 리스트에 들어 있는 각 문자열의 앞 뒤 공백을 제거한 새로운 리스트를 만든다. 
        "tags": [tag.strip() for tag in data.get("tags", [])],
        "comments": [],
        "created_at": datetime.now(timezone.utc)
    }
    # mongodb posts 컬렉션에 게시글(document)하나를 삽입한다. 
    result = posts_collection.insert_one(post)
    return jsonify({
        "message": "게시글이 등록되었습니다.",  
        # mongodb가 생성한 게시글의 고유 아이디  
        "id": str(result.inserted_id) # objectid를 문자열로 변환한다. 
    }), 201 #HTTP 상태코드로 리소스 생성 성공을 의미하마. 

# 게시글 상세 조회
@app.route("/api/posts/<post_id>", methods=["GET"])
def get_post(post_id):
    try:
        # URL에서 전달받은 게시물 ID를 ObjectId로 변환. 
        post_object_id = ObjectId(post_id)
    except InvalidId:
        return jsonify({"error": "잘못된 게시글 ID 입니다."}), 400
    post = posts_collection.find_one({"_id": post_object_id})
    if post is None:
        return jsonify({"error": "게시글을 찾을 수 없습니다."}), 404
    # MongoDB의 ObjectId를 문자열로 변환하고, 기존 _id 필드를 제거한다.
    post["id"] = str(post.pop("_id"))
    # 시드 데이터 중복 방지용 필드를 제거한다. 필드가 없어도 오류가 발생하지 않는다.
    post.pop("_seed_key", None)
    # created_at이 datetime 객체라면 JSON에서 사용할 수 있도록 ISO 8601 문자열로 변환한다.
    if isinstance(post.get("created_at"), datetime):
        post["created_at"] = post["created_at"].isoformat()
    return jsonify({"post": post}),200        

# AI 게시글 요약 API
@app.route("/api/posts/<post_id>/summary", methods=["POST"])
def summarize_posts(post_id):
    # URL에서 전달받은 게시글 ID를 ObjectId로 변환
    try:
        post_object_id = ObjectId(post_id)
    except InvalidId:
        return jsonify({
            "error": "잘못된 게시글 ID입니다."
        }), 400
    # MongoDB에서 게시글 조회
    post = posts_collection.find_one({
        "_id": post_object_id
    })
    if post is None:
        return jsonify({
            "error": "게시글을 찾을 수 없습니다."
        }), 404
    # 댓글 데이터 가져오기
    comments = post.get("comments", [])
    # 댓글 내용을 문자열로 변환
    # 댓글 내용을 문자열로 변환
    comment_text = "\n".join(
        f"- {comment.get('author', '익명')}: {comment.get('body', '')}"
        for comment in comments
    )
    # Gemini에 전달할 프롬프트 작성
    prompt = f"""
    다음 게시글의 핵심 내용을 한국어로 요약하세요.
    제목: {post.get("title", "")}
    본문: {post.get("body", "")}
    댓글:
    {comment_text if comment_text else "작성된 댓글이 없습니다."}
    게시글의 핵심 내용과 댓글에서 나타나는 주요 의견을
    중심으로 3~5문장으로 요약하세요.
    """
    # Gemini API 호출 및 예외 처리
    try:
        response = client.models.generate_content(
            model=os.getenv("GEMINI_MODEL"),
            contents=prompt
        )
        if not response.text:
            return jsonify({
                "error": "요약 결과를 생성하지 못했습니다."
            }), 500
        return jsonify({
            "summary": response.text
        }), 200
    except Exception:
        return jsonify({
            "error": "AI 요약 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요."
        }), 500
    
# comments 댓글 작성 - comments 배열에 dictionary 형태로 (Document) 형태로 들어감. data임.  
@app.route("/api/posts/<post_id>/comments", methods=["POST"])
def create_comments(post_id):
    # 게시글 아이디를 검증한다. 
    try:
        post_object_id = ObjectId(post_id)
    except InvalidId:
        return jsonify({"error": "잘못된 게시글 ID입니다."}), 400
    # 데이터를 딕셔너리 형태로 받는다
    data = request.get_json()
    # 딕셔너리가 들어오지 않았으면
    if not isinstance(data, dict):
        return jsonify({"error": "잘못된 요청 데이터입니다."}), 400
    # 바디가 문자열로 들어왔는지 그리고 공백을 제거했을때 비지 않았는지 
    if not isinstance(data.get("body"), str) or not data["body"].strip():
        return jsonify({"error": "댓글 내용은 필수입니다."}), 400
    # 작성자가 데이터로 들어왔는지, 그리고 문자열이 혹시 아닌지, 그리고 공백을 제거했는데 비지 않았는지
    if "author" in data and (
        not isinstance(data["author"], str)
        or not data["author"].strip()
    ):
        return jsonify({"error":"작성자는 비어 있을 수 없습니다."}), 400
    # 댓글 데이터 생성한다 공백을 제거해서 저자를 넣고, 공백 제거해서 바디를 넣고, 작성 시간을 넣는다. 
    comment = {
        "author": data.get("author", "anonymous").strip(),
        "body": data["body"].strip(),
        "created_at" : datetime.now(timezone.utc)
    }
    # 기존 게시글의 comments 배열에 댓글 추가 
    result = posts_collection.update_one(
        # 수정할 게시글을 검색하는 조건이다. 
        {"_id": post_object_id},
        # 새로운 배열을 추가한다. 
        {"$push": {"comments": comment}}
    )
    # 수정 대상 게시글이 존재했는지 확인. 
    if result.matched_count == 0:
        return jsonify({"error": "게시글을 찾을 수 없습니다."}), 404
    return jsonify({
        "message": "댓글이 등록되었습니다."
    }), 201

# flask 앱 객체를 생성한다. 
if __name__ == "__main__":
    app.run(debug=True, port=5000)
