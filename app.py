import os
import json
import time
from datetime import datetime, timezone
# MongoDB 컬렉션 가져오기
from pymongo.errors import PyMongoError
from database import posts_collection, usage_collection, chunks_collection
from dotenv import load_dotenv
from flask import Flask, jsonify, request, render_template
from bson import ObjectId
from bson.errors import InvalidId
from google import genai
from document import EmbeddingError, create_query_embedding
from search import calculate_similarities, load_chunks, search_top_k
from agent import run_agent, check_draft, MAX_REQUEST_CHARS as AGENT_MAX_REQUEST_CHARS
import rate_limit
from rate_limit import LimitExceeded

DEFAULT_K = 5
MAX_K = 50
MAX_QUESTION_CHARS = 1000
ASK_DEFAULT_K = 10
ASK_MAX_K = 20
MIN_RELEVANCE_SCORE = 0.15

# api 호출 관리하기 위한 환경변수를 사용하겠다. 
load_dotenv()
# Phoenix 트레이싱 (PHOENIX_ENABLED=1 일 때만, 기본은 꺼짐)
import tracing_phoenix
tracing_phoenix.setup()
# flask 앱 객체를 생성한다.
app = Flask(__name__)
# 관측·평가 화면 (/runs, /evals) - 로컬 개발용
from observe_views import bp as observe_bp
app.register_blueprint(observe_bp)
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

def retrieve_chunks(question, k):
    query_vector = create_query_embedding(question)
    chunks = load_chunks()
    if not chunks:
        return []
    scores = calculate_similarities(
        query_vector,
        chunks,
        metric="cosine"
    )
    return search_top_k(
        chunks,
        scores,
        k=k,
        higher_is_better=True
    )

# RAG 검색 API: 질문 검증 후 상위 k개 청크를 반환한다.
@app.post("/api/rag/search")
def rag_search():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON 요청 본문이 필요합니다."}), 400

    question = data.get("question")
    if not isinstance(question, str) or not question.strip():
        return jsonify({"error": "질문을 입력해 주세요."}), 400
    question = question.strip()
    if len(question) > MAX_QUESTION_CHARS:
        return jsonify({
            "error": f"질문이 너무 깁니다. {MAX_QUESTION_CHARS}자 이하로 입력해 주세요."
        }), 400

    k = data.get("k", DEFAULT_K)
    if isinstance(k, bool) or not isinstance(k, int):
        return jsonify({"error": "k는 1 이상의 정수여야 합니다."}), 400
    if k < 1 or k > MAX_K:
        return jsonify({
            "error": f"k는 1 이상 {MAX_K} 이하여야 합니다."
        }), 400

    try:
        results = retrieve_chunks(question, k)
        results, reranked = rerank_results(
            question,
            results,
            limit=k
        )
    except EmbeddingError as error:
        status_code = 502 if not error.retryable else 503
        return jsonify({
            "error": "임베딩 요청에 실패했습니다.",
            "retryable": error.retryable
        }), status_code
    except ValueError:
        return jsonify({"error": "임베딩 결과가 올바르지 않습니다."}), 500
    except PyMongoError:
        return jsonify({"error": "검색 저장소를 일시적으로 사용할 수 없습니다."}), 503
    except Exception:
        return jsonify({"error": "검색 중 내부 오류가 발생했습니다."}), 500

    if not results:
        return jsonify({"results": [], "count": 0}), 200

    serialized_results = []
    for rank, result in enumerate(results, start=1):
        chunk = result["chunk"]
        serialized_results.append({
            "rank": rank,
            "score": result["score"],
            "chunk_id": str(chunk.get("_id", "")),
            "title": chunk.get("title", ""),
            "post_id": chunk.get("post_id", ""),
            "record_type": chunk.get("record_type", ""),
            "record_index": chunk.get("record_index"),
            "chunk_index": chunk.get("chunk_index"),
            "seed_key": chunk.get("seed_key"),
            "chunk_text": chunk.get("chunk_text", "")
        })

    return jsonify({
        "results": serialized_results,
        "count": len(serialized_results)
    }), 200

# RAG 답변 API: 검색 결과를 출처 단위로 묶어 Gemini에 넘기고 답변/출처를 반환한다.
def llm_response_problem(response):
    try:
        text = (response.text or "").strip()
    except Exception:
        text = ""

    reasons = []
    for candidate in getattr(response, "candidates", None) or []:
        finish_reason = getattr(candidate, "finish_reason", None)
        value = getattr(finish_reason, "value", finish_reason)
        reasons.append(str(value).upper())

    blocked_reasons = (
        "SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII",
        "IMAGE_SAFETY", "IMAGE_PROHIBITED_CONTENT", "IMAGE_OTHER",
        "IMAGE_RECITATION", "MODEL_ARMOR"
    )
    truncated_reasons = ("MAX_TOKENS", "MALFORMED_RESPONSE", "MALFORMED_FUNCTION_CALL")

    if any(reason in blocked_reasons for reason in reasons):
        return "blocked", "LLM 응답이 차단되었습니다."
    if any(reason in truncated_reasons for reason in reasons):
        return "truncated", "LLM 답변이 잘렸거나 형식 오류입니다."
    if not text:
        if reasons:
            return "blocked", "LLM 응답이 차단되었습니다."
        return "empty", "LLM 응답이 비어 있습니다."
    return "ok", ""


def generate_content_retry(contents, attempts=2, delay=0.7):
    """LLM 호출이 일시 실패하면 짧게 재시도하고, 결과를 (response, problem, reason)으로 돌려준다."""
    last_problem = "empty"
    last_reason = "LLM 응답이 비어 있습니다."
    for attempt in range(attempts):
        try:
            response = client.models.generate_content(
                model=os.getenv("GEMINI_MODEL") or "",
                contents=contents
            )
            problem, problem_reason = llm_response_problem(response)
            if problem == "ok":
                return response, "ok", ""
            if problem in {"blocked", "truncated"}:
                return response, problem, problem_reason
            last_problem = problem
            last_reason = problem_reason
        except Exception as error:
            last_problem = "error"
            last_reason = str(error)
        if attempt < attempts - 1:
            time.sleep(delay)
    return None, last_problem, last_reason


def rerank_results(question, results, limit=5):
    """검색 후보를 질문에 직접 답하는 순서로 재정렬한다.

    LLM 판정이 실패하거나 형식이 깨지면 기존 순서를 그대로 쓴다.
    """
    if not results or len(results) <= 1:
        return results, False

    candidate_limit = min(len(results), max(10, limit))
    candidates = []
    for index, result in enumerate(results[:candidate_limit], start=1):
        chunk = result.get("chunk", {})
        text = (chunk.get("chunk_text", "") or "").replace("\n", " ")
        if len(text) > 1200:
            text = text[:1200] + " ..."
        candidates.append(
            f"{index}. id={chunk.get('_id')} | "
            f"{chunk.get('record_type', '')} / {chunk.get('title', '')}\n"
            f"{text}"
        )

    prompt = f"""
질문: {question}

아래 후보 중 질문에 직접 답하는 순서로 최대 {limit}개를 골라라.
관련이 없거나 직접 답이 아니면 뒤로 보내거나 빼라.
답변을 작성하지 말고, 선택한 id만 JSON 배열로 출력해라.
예: ["id1", "id2"]

{chr(10).join(candidates)}
"""
    response, problem, problem_reason = generate_content_retry(prompt)
    if response is None or problem != "ok":
        return results, False
    text = (response.text or "").strip()
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        return results, False
    ordered_ids = json.loads(text[start:end + 1])
    if not isinstance(ordered_ids, list):
        return results, False
    by_id = {str(result.get("chunk", {}).get("_id")): result for result in results}
    selected = []
    seen = set()
    for item in ordered_ids:
        if not isinstance(item, str):
            continue
        result = by_id.get(item)
        if result is None or item in seen:
            continue
        selected.append(result)
        seen.add(item)
        if len(selected) >= limit:
            break
    if not selected:
        return results, False
    for result in results:
        if len(selected) >= limit:
            break
        if result not in selected:
            selected.append(result)
    return selected[:limit], True


@app.post("/api/rag/ask")
def rag_ask():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON 요청 본문이 필요합니다."}), 400

    question = data.get("question")
    if not isinstance(question, str) or not question.strip():
        return jsonify({"error": "질문을 입력해 주세요."}), 400
    question = question.strip()
    if len(question) > MAX_QUESTION_CHARS:
        return jsonify({
            "error": f"질문이 너무 깁니다. {MAX_QUESTION_CHARS}자 이하로 입력해 주세요."
        }), 400

    k = data.get("k", ASK_DEFAULT_K)
    if isinstance(k, bool) or not isinstance(k, int):
        return jsonify({"error": "k는 1 이상의 정수여야 합니다."}), 400
    if k < 1 or k > ASK_MAX_K:
        return jsonify({
            "error": f"k는 1 이상 {ASK_MAX_K} 이하여야 합니다."
        }), 400

    try:
        results = retrieve_chunks(question, k)
        results, reranked = rerank_results(
            question,
            results,
            limit=min(5, k)
        )
    except EmbeddingError as error:
        status_code = 502 if not error.retryable else 503
        return jsonify({
            "error": "임베딩 요청에 실패했습니다.",
            "retryable": error.retryable
        }), status_code
    except ValueError:
        return jsonify({"error": "임베딩 결과가 올바르지 않습니다."}), 500
    except PyMongoError:
        return jsonify({"error": "검색 저장소를 일시적으로 사용할 수 없습니다."}), 503
    except Exception:
        return jsonify({"error": "검색 중 내부 오류가 발생했습니다."}), 500

    if not results:
        return jsonify({
            "answer": "제공된 문서에서 근거를 찾지 못했습니다.",
            "insufficient": True,
            "reason": "검색 결과가 없습니다.",
            "sources": []
        }), 200

    if results[0]["score"] < MIN_RELEVANCE_SCORE:
        return jsonify({
            "answer": "제공된 문서에서 근거를 찾지 못했습니다.",
            "insufficient": True,
            "reason": f"최고 검색 점수가 {MIN_RELEVANCE_SCORE} 미만입니다.",
            "sources": [
                {
                    "rank": i,
                    "score": result["score"],
                    "chunk_id": str(result["chunk"].get("_id", "")),
                    "title": result["chunk"].get("title", ""),
                    "post_id": result["chunk"].get("post_id", ""),
                    "record_type": result["chunk"].get("record_type", ""),
                    "record_index": result["chunk"].get("record_index"),
                    "chunk_index": result["chunk"].get("chunk_index"),
                    "seed_key": result["chunk"].get("seed_key"),
                    "chunk_text": result["chunk"].get("chunk_text", "")
                }
                for i, result in enumerate(results[:5], start=1)
            ]
        }), 200

    # 출처 단위(post_id + record_type + record_index)로 묶고, 출처당 최대 2청크만 쓴다.
    grouped = []
    seen_sources = {}
    for result in results:
        chunk = result["chunk"]
        source_key = (
            chunk.get("post_id"),
            chunk.get("record_type"),
            chunk.get("record_index"),
        )
        if source_key not in seen_sources:
            seen_sources[source_key] = len(grouped)
            grouped.append([])
        if len(grouped[seen_sources[source_key]]) < 2:
            grouped[seen_sources[source_key]].append(result)
        if len(grouped) >= 5:
            break

    context_lines = []
    sources = []
    for source_index, source_results in enumerate(grouped, start=1):
        for result in source_results:
            chunk = result["chunk"]
            context_lines.append(
                f"[{source_index}] ({chunk.get('record_type', '')} / "
                f"{chunk.get('title', '')} / chunk {chunk.get('chunk_index', '')})\n"
                f"{chunk.get('chunk_text', '')}"
            )
            sources.append({
                "rank": len(sources) + 1,
                "score": result["score"],
                "chunk_id": str(chunk.get("_id", "")),
                "title": chunk.get("title", ""),
                "post_id": chunk.get("post_id", ""),
                "record_type": chunk.get("record_type", ""),
                "record_index": chunk.get("record_index"),
                "chunk_index": chunk.get("chunk_index"),
                "seed_key": chunk.get("seed_key"),
                "chunk_text": chunk.get("chunk_text", "")
            })

    prompt = f"""
다음 검색 결과만 근거로 질문에 답해라.
검색 결과의 제목과 본문이 질문과 관련 있으면 답해라. 관련 문장이 있으면 인용하라.
정말 관련 내용이 없어서 답할 수 없을 때만 "제공된 문서에서 근거를 찾지 못했습니다."라고 답하고 추측하지 마라.
답변에서는 사용한 근거를 [1], [2] 형태로 표시해라.

질문: {question}

근거:
{chr(10).join(context_lines)}
"""
    model_name = os.getenv("GEMINI_MODEL")
    if not model_name:
        return jsonify({"error": "GEMINI_MODEL이 설정되지 않았습니다."}), 500
    try:
        response, problem, problem_reason = generate_content_retry(prompt)
        if response is None:
            return jsonify({"error": "답변 생성에 실패했습니다."}), 502
        if problem in {"blocked", "truncated"}:
            return jsonify({
                "answer": "제공된 문서에서 근거를 찾지 못했습니다.",
                "insufficient": True,
                "reason": problem_reason,
                "sources": []
            }), 200
        answer = (response.text or "").strip()
        if not answer:
            return jsonify({"error": "답변 생성이 비어 있습니다."}), 502
    except Exception:
        return jsonify({"error": "답변 생성에 실패했습니다."}), 502

    return jsonify({
        "answer": answer,
        "insufficient": False,
        "reason": "",
        "sources": sources
    }), 200

# 게시글 목록 조회
# 목록에 보여 줄 본문 길이 (전체 본문은 상세 화면에서)
POST_LIST_PREVIEW_CHARS = 150


@app.route("/api/posts", methods=["GET"])
def get_posts():
    # posts 컬렉션에서 전체 게시글(document)을 조회하고 작성일 기준 최신순으로 정렬하여 리스트로 변환 
    # 목록 화면용: 댓글은 빼고 목록에 필요한 필드만 가져온다 (DB 조회량·전송량 감소).
    # 본문은 앞부분만 보낸다. 전체 본문과 댓글은 게시글 상세(/api/posts/<id>)에서 본다.
    posts = list(
        posts_collection.find({}, {"title": 1, "body": 1, "author": 1, "tags": 1, "created_at": 1})
        .sort("created_at", -1)
    )
    # 전체 게시글(document)을 하나씩 조회힌다.  
    for post in posts:
        # mongodb가 각 게시물(document)에 부여한 고유 식별자 _Id를 제거하면서 가져와 문자열로 변환한 뒤, Id 키에 저장한다. 
        post["id"] = str(post.pop("_id"))
        # 각 게시글을 담고 잇는 python dict에서 _seed_key 와 해당 값을 제거
        post.pop("_seed_key", None)
        body = post.get("body") or ""
        post["body"] = body[:POST_LIST_PREVIEW_CHARS] + ("…" if len(body) > POST_LIST_PREVIEW_CHARS else "")
        post.setdefault("tags", [])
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

# 게시글 삭제
# 게시글만 지우면 chunks 컬렉션의 조각(임베딩)이 남아, 화면에서는 사라진 글을 RAG·Agent가 계속 근거로 인용한다.
# 그래서 조각을 먼저 지우고 게시글을 지운다. (조각 삭제가 실패하면 게시글도 남겨서 "유령 근거"가 생기지 않게 한다)
# 댓글은 게시글 문서 안(comments 배열)에 있어서 게시글과 함께 지워진다.
# 주의: 로그인 기능이 없어서 지금은 누구나 삭제할 수 있다.
@app.route("/api/posts/<post_id>", methods=["DELETE"])
def delete_post(post_id):
    try:
        post_object_id = ObjectId(post_id)
    except InvalidId:
        return jsonify({"error": "잘못된 게시글 ID 입니다."}), 400
    try:
        if posts_collection.find_one({"_id": post_object_id}, {"_id": 1}) is None:
            return jsonify({"error": "게시글을 찾을 수 없습니다."}), 404
        # chunks의 post_id는 문자열로 저장되어 있다 (document.py: str(post["_id"]))
        chunk_result = chunks_collection.delete_many({"post_id": post_id})
        posts_collection.delete_one({"_id": post_object_id})
    except PyMongoError:
        return jsonify({"error": "저장소를 일시적으로 사용할 수 없습니다."}), 503
    return jsonify({
        "message": "게시글이 삭제되었습니다.",
        "id": post_id,
        "deleted_chunks": chunk_result.deleted_count
    }), 200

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

# 로드밸런서(ELB) 뒤에 있을 때만 X-Forwarded-For를 믿는다. 직접 노출된 서버에서는 위조될 수 있다.
TRUST_PROXY = os.getenv("TRUST_PROXY") == "1"


def client_key():
    """비용 상한을 셀 사용자 단위. 로그인 기능이 생기면 로그인 사용자 ID로 바꾼다."""
    ip = request.remote_addr or "unknown"
    if TRUST_PROXY:
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded:
            ip = forwarded.split(",")[0].strip()
    return f"ip:{ip}"


def limit_response(exc):
    response = jsonify({"error": exc.message, "error_code": exc.code})
    response.status_code = exc.status
    if exc.retry_after:
        response.headers["Retry-After"] = str(exc.retry_after)
    return response


# 로드밸런서·모니터링용 상태 확인. DB 연결까지 확인한다.
@app.get("/healthz")
def healthz():
    try:
        posts_collection.database.client.admin.command("ping")
    except Exception:
        return jsonify({"status": "degraded", "db": "unreachable"}), 503
    return jsonify({"status": "ok"}), 200


# 8단계 Agent API: 자연어 요청을 분류하고 RAG/MCP tool을 골라 실행한 뒤 최종 답변을 돌려준다.
# 서비스화: 사용자별·전체 하루 한도, 토큰 예산, 동시 실행 수를 넘기면 LLM을 부르기 전에 거절한다.
@app.post("/api/agent/run")
def agent_run():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON 요청 본문이 필요합니다."}), 400
    text = data.get("request")
    if not isinstance(text, str) or not text.strip():
        return jsonify({"error": "요청 내용을 입력해 주세요."}), 400
    text = text.strip()
    if len(text) > AGENT_MAX_REQUEST_CHARS:
        return jsonify({
            "error": f"요청이 너무 깁니다. {AGENT_MAX_REQUEST_CHARS}자 이하로 입력해 주세요."
        }), 400
    key = client_key()
    try:
        with rate_limit.concurrency_slot():  # 자리부터 확인해야 거절된 요청이 하루 횟수를 깎지 않는다
            quota = rate_limit.check_and_count(usage_collection, key)
            result = run_agent(text)
    except LimitExceeded as exc:
        return limit_response(exc)
    except PyMongoError:
        return jsonify({"error": "저장소를 일시적으로 사용할 수 없습니다."}), 503
    except Exception:
        return jsonify({"error": "Agent 실행 중 오류가 발생했습니다."}), 500
    try:
        rate_limit.add_tokens(usage_collection, key, (result.get("metrics") or {}).get("tokens_total"))
    except PyMongoError:
        pass  # 토큰 합계 기록 실패가 답변을 막지는 않는다
    response = jsonify(result)
    response.headers["X-RateLimit-Remaining"] = str(quota["remaining"])
    return response, 200

# 9단계 "AI로 점검": 작성 화면의 초안(아직 저장하지 않은 글)을 점검해 6개 항목을 JSON으로 돌려준다.
# 글을 저장하지 않는다. 저장은 사용자가 "게시글 등록"을 눌러 /api/posts로만 한다.
DRAFT_MAX_TITLE = 200
DRAFT_MAX_BODY = 5000


@app.post("/api/agent/check-draft")
def agent_check_draft():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "JSON 요청 본문이 필요합니다."}), 400
    title = data.get("title") or ""
    body = data.get("body") or ""
    tags = data.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    if not isinstance(title, str) or not isinstance(body, str) or not isinstance(tags, list):
        return jsonify({"error": "제목·본문은 문자열, 태그는 목록이어야 합니다."}), 400
    title, body = title.strip(), body.strip()
    if not body:
        return jsonify({"error": "점검하려면 본문을 입력해 주세요."}), 400
    if len(title) > DRAFT_MAX_TITLE or len(body) > DRAFT_MAX_BODY:
        return jsonify({"error": f"제목은 {DRAFT_MAX_TITLE}자, 본문은 {DRAFT_MAX_BODY}자 이하로 입력해 주세요."}), 400
    key = client_key()
    try:
        with rate_limit.concurrency_slot():
            quota = rate_limit.check_and_count(usage_collection, key)
            result = check_draft(title, body, [str(t) for t in tags][:10])
    except LimitExceeded as exc:
        return limit_response(exc)
    except PyMongoError:
        return jsonify({"error": "저장소를 일시적으로 사용할 수 없습니다."}), 503
    except Exception:
        return jsonify({"error": "AI 점검 중 오류가 발생했습니다."}), 500
    try:
        rate_limit.add_tokens(usage_collection, key, (result.get("metrics") or {}).get("tokens_total"))
    except PyMongoError:
        pass
    response = jsonify(result)
    response.headers["X-RateLimit-Remaining"] = str(quota["remaining"])
    return response, 200

# flask 앱 객체를 생성한다. 
if __name__ == "__main__":
    app.run(debug=True, port=5001)
