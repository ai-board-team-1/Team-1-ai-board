
import os
import sys
import re
import time
import hashlib
from pathlib import Path
import numpy as np
from dotenv import load_dotenv
from openai import (
    OpenAI,
    APIStatusError,
    APIConnectionError,
    APITimeoutError,
    RateLimitError,
)
# --------------------------------------------------
# 1. 프로젝트 설정
# --------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR))
load_dotenv(ROOT_DIR / ".env", override=True)
from database import posts_collection, chunks_collection
KURE_API_KEY = os.getenv("KURE_API_KEY")
if not KURE_API_KEY:
    raise ValueError("KURE_API_KEY가 설정되지 않았습니다.")
client = OpenAI(
    base_url="https://kure.kullm.ai/api/v1",
    api_key=KURE_API_KEY
)
MODEL = "kure-v3-20261016"
DIMENSION = 2048
TARGET_SIZE = 256
MAX_SIZE = 384
OVERLAP = 0
TOKEN_REQUEST_DELAY = 0.2
EMBEDDING_BATCH_SIZE = 8
API_MAX_ATTEMPTS = 3
API_RETRY_DELAY = 2.0
QUERY_EMBEDDING_MAX_ATTEMPTS = 2
QUERY_EMBEDDING_RETRY_DELAY = 1.0

# --------------------------------------------------
# 1-1. 임베딩 API 재시도
# --------------------------------------------------
class EmbeddingError(RuntimeError):
    def __init__(self, message, retryable=False, status_code=None):
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code

def is_retryable_embedding_error(error):
    if isinstance(error, (APITimeoutError, APIConnectionError, RateLimitError)):
        return True
    if isinstance(error, APIStatusError):
        return error.status_code in {408, 429, 500, 502, 503, 504}
    return False

def call_with_retry(
    callback,
    max_attempts=API_MAX_ATTEMPTS,
    retry_delay=API_RETRY_DELAY
):
    """일시적인 임베딩 API 오류만 재시도한다. 인증/잘못된 요청은 즉시 실패시킨다."""
    for attempt in range(1, max_attempts + 1):
        try:
            return callback()
        except Exception as error:
            retryable = is_retryable_embedding_error(error)
            if not retryable:
                raise EmbeddingError(
                    "임베딩 요청이 거부되었습니다.",
                    retryable=False,
                    status_code=getattr(error, "status_code", None)
                ) from error
            if attempt == max_attempts:
                raise EmbeddingError(
                    "임베딩 서비스가 일시적으로 실패했습니다.",
                    retryable=True,
                    status_code=getattr(error, "status_code", None)
                ) from error
            wait_time = retry_delay * attempt
            print(f"{wait_time}초 후 다시 시도합니다. ({attempt}/{max_attempts - 1})")
            time.sleep(wait_time)
    raise EmbeddingError("임베딩 API 요청이 실패했습니다.")

# --------------------------------------------------
# 2. KURE 토큰 수 측정
# --------------------------------------------------
def count_tokens(text):
    def request():
        return client.embeddings.create(
            model=MODEL,
            input=[text],
            extra_body={
                "input_type": "document"
            }
        )

    response = call_with_retry(request)
    if response.usage is None:
        raise RuntimeError("KURE API에서 토큰 수를 반환하지 않았습니다.")
    time.sleep(TOKEN_REQUEST_DELAY)
    return response.usage.prompt_tokens
# --------------------------------------------------
# 3. 게시글 구조 단위 분리
# --------------------------------------------------
def split_body_into_units(body):
    lines = body.splitlines()
    units = []
    pending_headings = []
    current_lines = []
    code_lines = []
    in_code_block = False
    code_fence = None
    def save_unit(lines_to_save, structure_type):
        text = "\n".join(lines_to_save).strip()
        if text:
            units.append({
                "structure_type": structure_type,
                "text": text
            })
    def flush_paragraph():
        nonlocal current_lines, pending_headings
        if current_lines:
            combined = pending_headings + current_lines
            save_unit(combined, "paragraph")
            current_lines = []
            pending_headings = []
    for line in lines:
        stripped = line.strip()
        fence_match = re.match(
            r"^\s*(```+|~~~+)",
            line
        )
        # 코드 블록 내부
        if in_code_block:
            code_lines.append(line)
            if (
                fence_match
                and fence_match.group(1)[0] == code_fence[0]
                and len(fence_match.group(1)) >= len(code_fence)
            ):
                save_unit(
                    pending_headings + code_lines,
                    "code_block"
                )
                code_lines = []
                pending_headings = []
                in_code_block = False
                code_fence = None
            continue
        # 코드 블록 시작
        if fence_match:
            flush_paragraph()
            in_code_block = True
            code_fence = fence_match.group(1)
            code_lines = [line]
            continue
        # Markdown 제목
        if re.match(r"^\s{0,3}#{1,6}\s+", line):
            flush_paragraph()
            pending_headings.append(line)
            continue
        # 문단 구분
        if not stripped:
            flush_paragraph()
            continue
        current_lines.append(line)
    flush_paragraph()
    # 종료 fence가 없는 코드 블록
    if code_lines:
        save_unit(
            pending_headings + code_lines,
            "code_block"
        )
    # 마지막 독립 제목
    elif pending_headings:
        save_unit(pending_headings, "heading")
    return units
# --------------------------------------------------
# 4. 임베딩 입력 텍스트 생성
# --------------------------------------------------
def prepare_embedding_text(title, tags, body):
    return (
        f"title: {title or 'none'} | "
        f"tags: {tags} | "
        f"text: {body}"
    )
# --------------------------------------------------
# 5. 게시글 및 댓글 문서 생성
# --------------------------------------------------
def build_documents(posts):
    documents = []
    for post in posts:
        post_id = str(post["_id"])
        title = str(post.get("title", ""))
        body = str(post.get("body", ""))
        tags = post.get("tags", [])
        if not isinstance(tags, list):
            tags = []
        tag_text = ", ".join(
            str(tag) for tag in tags
        )
        # 게시글은 독립 문서
        documents.append({
            "post_id": post_id,
            "seed_key": post.get("_seed_key"),
            "record_type": "post",
            "record_index": 0,
            "title": title,
            "tags": tag_text,
            "author": post.get("author"),
            "created_at": post.get("created_at"),
            "body": body
        })
        # 댓글은 각각 독립 문서
        comments = post.get("comments") or []
        for comment_index, comment in enumerate(comments):
            if not isinstance(comment, dict):
                continue
            comment_body = str(
                comment.get("body", "")
            )
            if not comment_body.strip():
                continue
            documents.append({
                "post_id": post_id,
                "seed_key": post.get("_seed_key"),
                "record_type": "comment",
                "record_index": comment_index,
                "title": title,
                "tags": tag_text,
                "author": post.get("author"),
                "created_at": post.get("created_at"),
                "comment_author": comment.get("author"),
                "comment_created_at": comment.get("created_at"),
                "body": comment_body
            })
    return documents
# --------------------------------------------------
# 6. 구조 단위 기반 청킹
# --------------------------------------------------
def create_chunks(documents):
    chunks = []
    for document_index, document in enumerate(documents, start=1):
        units = split_body_into_units(
            document["body"]
        )
        if not units:
            continue
        current_units = []
        current_tokens = 0
        chunk_index = 0
        def save_chunk(selected_units, token_count):
            nonlocal chunk_index
            if not selected_units:
                return
            chunk_index += 1  # 이 줄을 이동해야 함
            chunk_body = "\n\n".join(
                unit["text"]
                for unit in selected_units
            )
            embedding_text = prepare_embedding_text(
                document["title"],
                document["tags"],
                chunk_body
            )
            chunks.append({
                **{
                    key: value
                    for key, value in document.items()
                    if key != "body"
                },
                "chunk_index": chunk_index,
                "chunk_text": chunk_body,
                "embedding_text": embedding_text,
                "token_count": token_count,
                "embedding_model": MODEL,
                "embedding_dimension": DIMENSION,
                "structure_types": list(dict.fromkeys(
                    unit["structure_type"]
                    for unit in selected_units
                ))
            })
        for unit in units:
            candidate_units = current_units + [unit]
            candidate_body = "\n\n".join(
                item["text"]
                for item in candidate_units
            )
            candidate_text = prepare_embedding_text(
                document["title"],
                document["tags"],
                candidate_body
            )
            candidate_tokens = count_tokens(candidate_text)
            # 현재 청크에 추가하면 최대 크기 초과
            if candidate_tokens > MAX_SIZE and current_units:
                save_chunk(
                    current_units,
                    current_tokens
                )
                current_units = [unit]
                single_text = prepare_embedding_text(
                    document["title"],
                    document["tags"],
                    unit["text"]
                )
                current_tokens = count_tokens(single_text)
                if current_tokens > MAX_SIZE:
                    raise ValueError(
                        f"단일 구조 단위가 최대 토큰 수를 초과했습니다. "
                        f"문서={document['record_type']}, "
                        f"post_id={document['post_id']}, "
                        f"토큰={current_tokens}"
                    )
            else:
                current_units = candidate_units
                current_tokens = candidate_tokens
            # 목표 크기에 도달하면 저장
            if current_tokens >= TARGET_SIZE:
                save_chunk(
                    current_units,
                    current_tokens
                )
                current_units = []
                current_tokens = 0
        # 마지막 잔여 청크
        if current_units:
            save_chunk(
                current_units,
                current_tokens
            )
        print(
            f"청킹 진행: {document_index}/{len(documents)}"
        )
    return chunks
# --------------------------------------------------
# 7-1. KURE-v3 임베딩 생성
# --------------------------------------------------
def create_embeddings(chunks):
    vectors = []
    texts = [
        chunk["embedding_text"]
        for chunk in chunks
    ]
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[
            start:start + EMBEDDING_BATCH_SIZE
        ]

        def request(batch=batch):
            return client.embeddings.create(
                model=MODEL,
                input=batch,
                extra_body={
                    "input_type": "document"
                }
            )

        response = call_with_retry(request)
        if len(response.data) != len(batch):
            raise RuntimeError(
                "요청한 문서 수와 임베딩 응답 수가 다릅니다."
            )
        # item은 Kure api가 반환한 임베딩 결과 객체 하나임
        for item in response.data:
            vector = item.embedding
            if len(vector) != DIMENSION:
                raise ValueError(
                    f"임베딩 차원 불일치: {len(vector)}"
                )
            vectors.append(
                [float(value) for value in vector]
            )
        print(
            f"임베딩 진행: "
            f"{min(start + EMBEDDING_BATCH_SIZE, len(texts))}"
            f"/{len(texts)}"
        )
        time.sleep(TOKEN_REQUEST_DELAY)
    return vectors
# --------------------------------------------------
# 7-2. 사용자 질문 임베딩 생성
# --------------------------------------------------
def create_query_embedding(query):
    def request():
        return client.embeddings.create(
            model=MODEL,
            input=[query],
            extra_body={
                "input_type": "query"
            }
        )

    response = call_with_retry(
        request,
        max_attempts=QUERY_EMBEDDING_MAX_ATTEMPTS,
        retry_delay=QUERY_EMBEDDING_RETRY_DELAY
    )
    vector = np.asarray(
        response.data[0].embedding,
        dtype=np.float64
    )
    if len(vector) != DIMENSION:
        raise ValueError(
            f"임베딩 차원 불일치: {len(vector)}"
        )
    norm = np.linalg.norm(vector)
    print("질문:", query)
    print("모델:", MODEL)
    print("차원:", len(vector))
    print("L2 norm:", norm)
    return vector
# --------------------------------------------------
# 8. MongoDB 저장
# --------------------------------------------------
def save_chunks(chunks, vectors):
    if len(chunks) != len(vectors):
        raise ValueError(
            "청크 개수와 임베딩 벡터 개수가 다릅니다."
        )
    operations = []
    for chunk, vector in zip(chunks, vectors):
        chunk_id_source = (
            f"{chunk['post_id']}|"
            f"{chunk['record_type']}|"
            f"{chunk['record_index']}|"
            f"{chunk['chunk_index']}"
        )
        chunk_id = hashlib.sha256(
            chunk_id_source.encode("utf-8")
        ).hexdigest()
        document = {
            **chunk,
            "embedding": vector,
            "embedding_model": MODEL,
            "embedding_dimension": DIMENSION
        }
        operations.append({
            "_id": chunk_id,
            "document": document
        })
    for item in operations:
        chunks_collection.update_one(
            {"_id": item["_id"]},
            {"$set": item["document"]},
            upsert=True
        )
    print(
        f"\nMongoDB 저장 완료: {len(operations)}개"
    )
def validate_chunks(chunks, vectors):
    """청크 수, 차원, 정규화, 필수 메타데이터를 확인한다."""
    if len(chunks) != len(vectors):
        raise ValueError("청크 수와 임베딩 벡터 수가 다릅니다.")

    dimensions = {len(vector) for vector in vectors}
    if dimensions != {DIMENSION}:
        raise ValueError(f"임베딩 차원이 일치하지 않습니다: {dimensions}")

    norms = [
        float(np.linalg.norm(np.asarray(vector, dtype=np.float64)))
        for vector in vectors
    ]
    if any(not 0.999 <= norm <= 1.001 for norm in norms):
        raise ValueError("정규화되지 않은 임베딩이 있습니다.")

    required_fields = (
        "post_id",
        "title",
        "chunk_text",
        "chunk_index",
        "record_type",
        "embedding_model",
        "embedding_dimension",
    )
    for chunk, vector in zip(chunks, vectors):
        missing = [
            field for field in required_fields
            if field not in chunk
        ]
        if missing:
            raise ValueError(f"필수 메타데이터가 없습니다: {missing}")
        if len(vector) != chunk["embedding_dimension"]:
            raise ValueError("저장된 임베딩 차원과 메타데이터가 다릅니다.")

    print(f"검증 완료: 청크 {len(chunks)}개, 차원 {DIMENSION}, 정규화 확인")


# --------------------------------------------------
# 9. 실행
# --------------------------------------------------
def main():
    print("=" * 60)
    print("KURE-v3 문서 청킹 및 임베딩")
    print("=" * 60)
    # 실제 데이터 전체(청킹 실험용 포함)를 처리한다
    posts = list(posts_collection.find({}))
    if not posts:
        raise ValueError("처리할 게시글이 없습니다.")
    print(f"\n조회 게시글: {len(posts)}개")
    documents = build_documents(posts)
    print("\n===== 문서 구성 =====")
    post_count = sum(
        doc["record_type"] == "post"
        for doc in documents
    )
    comment_count = sum(
        doc["record_type"] == "comment"
        for doc in documents
    )
    print(f"게시글 문서: {post_count}개")
    print(f"댓글 문서: {comment_count}개")
    print(f"전체 문서: {len(documents)}개")
    print("\n===== 청킹 시작 =====")
    chunks = create_chunks(documents)
    if not chunks:
        raise ValueError("생성된 청크가 없습니다.")
    token_counts = [
        chunk["token_count"]
        for chunk in chunks
    ]
    print("\n===== 청킹 결과 =====")
    print(f"전체 청크: {len(chunks)}개")
    print(f"평균 토큰: {np.mean(token_counts):.2f}")
    print(f"중앙값: {np.median(token_counts):.2f}")
    print(f"최대 토큰: {max(token_counts)}")
    print("\n===== 유형별 청크 =====")
    for record_type in ("post", "comment"):
        count = sum(
            chunk["record_type"] == record_type
            for chunk in chunks
        )
        print(f"{record_type}: {count}개")
    # 청킹 결과 검증
    if any(count > MAX_SIZE for count in token_counts):
        raise ValueError("최대 토큰 수를 초과한 청크가 있습니다.")
    print("\n===== KURE-v3 임베딩 시작 =====")
    vectors = create_embeddings(chunks)
    validate_chunks(chunks, vectors)
    print("\n===== MongoDB 저장 시작 =====")
    save_chunks(chunks, vectors)
    print("\n===== 최종 확인 =====")
    print(
        "MongoDB 청크 수:",
        chunks_collection.count_documents({})
    )
    print("\n작업 완료")
if __name__ == "__main__":
    main()
