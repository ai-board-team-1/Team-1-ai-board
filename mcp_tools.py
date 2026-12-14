import os
import sys
import time
import re
import json
from datetime import datetime, timezone
from difflib import SequenceMatcher
from bson import ObjectId
from pymongo.errors import PyMongoError
from google import genai
from database import posts_collection, tool_logs_collection
import hashlib
import numpy as np
from contextlib import redirect_stdout
from document import MODEL, DIMENSION, create_chunks, create_embeddings
from database import posts_collection, chunks_collection, tool_logs_collection

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

def record_tool_call(tool_name, arguments, status, result_count=0, error=None, processing_time_ms=0):
    try:
        tool_logs_collection.insert_one({
            "tool_name": tool_name,
            "arguments": arguments,
            "status": status,
            "result_count": result_count,
            "error": error,
            "processing_time_ms": processing_time_ms,
            "created_at": datetime.now(timezone.utc)
        })
    except Exception as exc:
        print(f"도구 로그 저장 실패: {exc}", file=sys.stderr)

def run_logged_tool(tool_name, arguments, operation):
    start_time = time.perf_counter()
    try:
        result = operation()
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        record_tool_call(
            tool_name,
            arguments,
            "success",
            result.get("count", 0),
            processing_time_ms=elapsed_ms
        )
        return result
    except ValueError as exc:
        error = str(exc)
    except PyMongoError:
        error = "MongoDB 조회에 실패했습니다."
    except Exception:
        error = "도구 실행 중 오류가 발생했습니다."
    elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
    record_tool_call(
        tool_name,
        arguments,
        "error",
        error=error,
        processing_time_ms=elapsed_ms
    )
    return {"success": False, "error": error}

def search_posts(keyword: str, limit: int = 5) -> dict:
    def operation():
        if not isinstance(keyword, str) or not keyword.strip():
            raise ValueError("검색어를 입력해 주세요.")
        if len(keyword.strip()) > 100:
            raise ValueError("검색어는 100자 이하여야 합니다.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise ValueError("limit은 1 이상 20 이하의 정수여야 합니다.")
        pattern = re.escape(keyword.strip())
        posts = list(posts_collection.find({"$or": [{"title": {"$regex": pattern, "$options": "i"}}, {"body": {"$regex": pattern, "$options": "i"}}, {"tags": {"$regex": pattern, "$options": "i"}}]}, {"title": 1, "body": 1, "author": 1, "tags": 1, "created_at": 1}).sort("created_at", -1).limit(limit))
        results = []
        for post in posts:
            post["id"] = str(post.pop("_id"))
            post.pop("_seed_key", None)
            if isinstance(post.get("created_at"), datetime):
                post["created_at"] = post["created_at"].isoformat()
            results.append(post)
        return {"success": True, "count": len(results), "posts": results}
    return run_logged_tool("search_posts", {"keyword": keyword, "limit": limit}, operation)

def get_post(post_id: str) -> dict:
    def operation():
        if not isinstance(post_id, str) or not ObjectId.is_valid(post_id):
            raise ValueError("잘못된 게시글 ID입니다.")
        post = posts_collection.find_one({"_id": ObjectId(post_id)})
        if post is None:
            raise ValueError("게시글을 찾을 수 없습니다.")
        post["id"] = str(post.pop("_id"))
        post.pop("_seed_key", None)
        if isinstance(post.get("created_at"), datetime):
            post["created_at"] = post["created_at"].isoformat()
        return {"success": True, "count": 1, "post": post}
    return run_logged_tool("get_post", {"post_id": post_id}, operation)

def suggest_tags(content: str) -> dict:
    def operation():
        if not isinstance(content, str) or not content.strip():
            raise ValueError("게시글 내용을 입력해 주세요.")
        if len(content) > 5000:
            raise ValueError("게시글 내용은 5000자 이하여야 합니다.")
        response = client.models.generate_content(model=os.getenv("GEMINI_MODEL") or "", contents=f"다음 게시글에 적합한 한국어 태그를 5개 이내로 추천해라. 설명 없이 JSON 배열만 반환해라. 예: [\"RAG\", \"임베딩\"]\n게시글:\n{content}")
        if not response.text:
            raise ValueError("태그 추천 결과가 비어 있습니다.")
        text = response.text.strip()
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end == -1:
            raise ValueError("태그 추천 결과의 JSON 형식이 올바르지 않습니다.")
        tags = json.loads(text[start:end + 1])
        if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
            raise ValueError("태그 추천 결과가 문자열 배열이 아닙니다.")
        tags = [tag.strip() for tag in tags if tag.strip()][:5]
        return {"success": True, "count": len(tags), "tags": tags}
    return run_logged_tool("suggest_tags", {"content": content[:200]}, operation)

def detect_duplicate(title: str, body: str, limit: int = 5) -> dict:
    def operation():
        if not isinstance(title, str) or not title.strip():
            raise ValueError("게시글 제목을 입력해 주세요.")
        if not isinstance(body, str) or not body.strip():
            raise ValueError("게시글 본문을 입력해 주세요.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise ValueError("limit은 1 이상 20 이하의 정수여야 합니다.")
        def normalize(value):
            return re.sub(r"\s+", " ", value.strip().lower())
        new_title = normalize(title)
        new_body = normalize(body)
        new_hash = hashlib.sha256(f"{new_title}\n{new_body}".encode("utf-8")).hexdigest()
        posts = list(posts_collection.find(
            {},
            {"title": 1, "body": 1, "author": 1, "created_at": 1}
        ))
        new_document = {
            "post_id": "__new_post__",
            "record_type": "post",
            "record_index": 0,
            "title": title,
            "tags": [],
            "author": None,
            "created_at": None,
            "body": body
        }
        with redirect_stdout(sys.stderr):
            new_chunks = create_chunks([new_document])
            new_vectors = create_embeddings(new_chunks)
        if not new_vectors:
            raise ValueError("새 게시글의 임베딩 생성에 실패했습니다.")
        new_matrix = np.asarray(new_vectors, dtype=np.float32)
        if new_matrix.ndim != 2 or new_matrix.shape[1] != DIMENSION:
            raise ValueError("새 게시글 임베딩 차원이 올바르지 않습니다.")
        new_norms = np.linalg.norm(new_matrix, axis=1, keepdims=True)
        if np.any(new_norms == 0):
            raise ValueError("새 게시글 임베딩에 영벡터가 포함되어 있습니다.")
        new_matrix = new_matrix / new_norms
        existing_chunks = chunks_collection.find(
            {
                "record_type": "post",
                "embedding_model": MODEL,
                "embedding_dimension": DIMENSION
            },
            {"post_id": 1, "embedding": 1}
        )
        vectors_by_post = {}
        for chunk in existing_chunks:
            post_id = chunk.get("post_id")
            embedding = chunk.get("embedding")
            if post_id is None or embedding is None:
                continue
            vector = np.asarray(embedding, dtype=np.float32)
            if vector.shape != (DIMENSION,):
                continue
            norm = np.linalg.norm(vector)
            if norm == 0:
                continue
            vectors_by_post.setdefault(str(post_id), []).append(vector / norm)
        posts_by_id = {str(post["_id"]): post for post in posts}
        matches = []
        for post in posts:
            post_id = str(post["_id"])
            old_title_raw = post.get("title", "")
            old_body_raw = post.get("body", "")
            old_title = normalize(old_title_raw)
            old_body = normalize(old_body_raw)
            raw_exact = title == old_title_raw and body == old_body_raw
            normalized_exact = new_title == old_title and new_body == old_body
            old_hash = hashlib.sha256(
                f"{old_title}\n{old_body}".encode("utf-8")
            ).hexdigest()
            hash_match = new_hash == old_hash
            title_score = SequenceMatcher(None, new_title, old_title).ratio()
            body_score = SequenceMatcher(None, new_body, old_body).ratio()
            string_similarity = (title_score * 0.4) + (body_score * 0.6)
            embedding_similarity = None
            old_vectors = vectors_by_post.get(post_id)
            if old_vectors:
                old_matrix = np.vstack(old_vectors)
                similarity_matrix = new_matrix @ old_matrix.T
                new_to_old = similarity_matrix.max(axis=1).mean()
                old_to_new = similarity_matrix.max(axis=0).mean()
                embedding_similarity = float((new_to_old + old_to_new) / 2)
            is_match = (
                raw_exact
                or normalized_exact
                or hash_match
                or string_similarity >= 0.75
                or (
                    embedding_similarity is not None
                    and embedding_similarity >= 0.85
                )
            )
            if is_match:
                matches.append({
                    "id": post_id,
                    "title": old_title_raw,
                    "author": post.get("author", ""),
                    "raw_exact": raw_exact,
                    "normalized_exact": normalized_exact,
                    "hash_match": hash_match,
                    "string_similarity": round(string_similarity, 4),
                    "embedding_similarity": (
                        round(embedding_similarity, 4)
                        if embedding_similarity is not None
                        else None
                    ),
                    "similarity": round(
                        max(
                            string_similarity,
                            embedding_similarity or 0
                        ),
                        4
                    )
                })
        matches.sort(
            key=lambda item: (
                item["raw_exact"],
                item["normalized_exact"],
                item["hash_match"],
                item["similarity"]
            ),
            reverse=True
        )
        matches = matches[:limit]
        return {
            "success": True,
            "is_duplicate": len(matches) > 0,
            "count": len(matches),
            "thresholds": {
                "string_similarity": 0.75,
                "embedding_similarity": 0.85
            },
            "matches": matches
        }
    return run_logged_tool(
        "detect_duplicate",
        {"title": title, "body": body[:200], "limit": limit},
        operation
    )

import os
import re
import json
from datetime import datetime, timezone
from difflib import SequenceMatcher
from bson import ObjectId
from pymongo.errors import PyMongoError
from google import genai
from database import posts_collection, tool_logs_collection

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

def record_tool_call(tool_name, arguments, status, result_count=0, error=None):
    try:
        tool_logs_collection.insert_one({
            "tool_name": tool_name,
            "arguments": arguments,
            "status": status,
            "result_count": result_count,
            "error": error,
            "created_at": datetime.now(timezone.utc)
        })
    except Exception as exc:
        print(f"도구 로그 저장 실패: {exc}")

def run_logged_tool(tool_name, arguments, operation):
    try:
        result = operation()
        record_tool_call(tool_name, arguments, "success", result.get("count", 0))
        return result
    except ValueError as exc:
        record_tool_call(tool_name, arguments, "error", error=str(exc))
        return {"success": False, "error": str(exc)}
    except PyMongoError:
        record_tool_call(tool_name, arguments, "error", error="MongoDB 조회에 실패했습니다.")
        return {"success": False, "error": "MongoDB 조회에 실패했습니다."}
    except Exception:
        record_tool_call(tool_name, arguments, "error", error="도구 실행 중 오류가 발생했습니다.")
        return {"success": False, "error": "도구 실행 중 오류가 발생했습니다."}

def search_posts(keyword: str, limit: int = 5) -> dict:
    def operation():
        if not isinstance(keyword, str) or not keyword.strip():
            raise ValueError("검색어를 입력해 주세요.")
        if len(keyword.strip()) > 100:
            raise ValueError("검색어는 100자 이하여야 합니다.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
            raise ValueError("limit은 1 이상 20 이하의 정수여야 합니다.")
        pattern = re.escape(keyword.strip())
        posts = list(posts_collection.find({"$or": [{"title": {"$regex": pattern, "$options": "i"}}, {"body": {"$regex": pattern, "$options": "i"}}, {"tags": {"$regex": pattern, "$options": "i"}}]}, {"title": 1, "body": 1, "author": 1, "tags": 1, "created_at": 1}).sort("created_at", -1).limit(limit))
        results = []
        for post in posts:
            post["id"] = str(post.pop("_id"))
            post.pop("_seed_key", None)
            if isinstance(post.get("created_at"), datetime):
                post["created_at"] = post["created_at"].isoformat()
            results.append(post)
        return {"success": True, "count": len(results), "posts": results}
    return run_logged_tool("search_posts", {"keyword": keyword, "limit": limit}, operation)

def get_post(post_id: str) -> dict:
    def operation():
        if not isinstance(post_id, str) or not ObjectId.is_valid(post_id):
            raise ValueError("잘못된 게시글 ID입니다.")
        post = posts_collection.find_one({"_id": ObjectId(post_id)})
        if post is None:
            raise ValueError("게시글을 찾을 수 없습니다.")
        post["id"] = str(post.pop("_id"))
        post.pop("_seed_key", None)
        if isinstance(post.get("created_at"), datetime):
            post["created_at"] = post["created_at"].isoformat()
        return {"success": True, "count": 1, "post": post}
    return run_logged_tool("get_post", {"post_id": post_id}, operation)

def suggest_tags(content: str) -> dict:
    def operation():
        if not isinstance(content, str) or not content.strip():
            raise ValueError("게시글 내용을 입력해 주세요.")
        if len(content) > 5000:
            raise ValueError("게시글 내용은 5000자 이하여야 합니다.")
        response = client.models.generate_content(model=os.getenv("GEMINI_MODEL") or "", contents=f"다음 게시글에 적합한 한국어 태그를 5개 이내로 추천해라. 설명 없이 JSON 배열만 반환해라. 예: [\"RAG\", \"임베딩\"]\n게시글:\n{content}")
        if not response.text:
            raise ValueError("태그 추천 결과가 비어 있습니다.")
        text = response.text.strip()
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end == -1:
            raise ValueError("태그 추천 결과의 JSON 형식이 올바르지 않습니다.")
        tags = json.loads(text[start:end + 1])
        if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
            raise ValueError("태그 추천 결과가 문자열 배열이 아닙니다.")
        tags = [tag.strip() for tag in tags if tag.strip()][:5]
        return {"success": True, "count": len(tags), "tags": tags}
    return run_logged_tool("suggest_tags", {"content": content[:200]}, operation)