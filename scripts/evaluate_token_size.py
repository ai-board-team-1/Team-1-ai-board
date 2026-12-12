import os
import sys
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI
# --------------------------------------------------
# 1. 프로젝트 경로 및 환경변수
# --------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
load_dotenv(ROOT_DIR / ".env")
from database import posts_collection
QUESTIONS_PATH = ROOT_DIR / "data" / "questions.json"
OUTPUT_DIR = ROOT_DIR / "results" / "chunking_evaluation"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
# --------------------------------------------------
# 2. KURE-v3 API 클라이언트
# --------------------------------------------------
KURE_API_KEY = os.getenv("KURE_API_KEY")
if not KURE_API_KEY:
    raise ValueError("KURE_API_KEY가 설정되지 않았습니다.")
kure_client = OpenAI(
    base_url="https://kure.kullm.ai/api/v1",
    api_key=KURE_API_KEY
)
MODEL = "kure-v3-20261016"
EMBEDDING_DIMENSION = 2048
# --------------------------------------------------
# 3. A/B/C 청킹 설정
# --------------------------------------------------
CHUNK_CONFIGS = {
    "A": {
        "target_size": 128,
        "max_size": 192,
        "overlap": 0
    },
    "B": {
        "target_size": 256,
        "max_size": 384,
        "overlap": 0
    },
    "C": {
        "target_size": 384,
        "max_size": 512,
        "overlap": 0
    }
}
# --------------------------------------------------
# 4. 평가 질문 불러오기
# --------------------------------------------------
with open(QUESTIONS_PATH, "r", encoding="utf-8") as file:
    questions = json.load(file)
if not questions:
    raise ValueError("평가 질문이 없습니다.")
print(f"평가 질문: {len(questions)}개")
# --------------------------------------------------
# 5. MongoDB 게시글 조회
# --------------------------------------------------
posts = list(
    posts_collection.find(
        {},
        {
            "title": 1,
            "body": 1,
            "tags": 1,
            "author": 1,
            "created_at": 1,
            "comments": 1,
            "_seed_key": 1
        }
    )
)
if not posts:
    raise ValueError("MongoDB에 게시글이 없습니다.")
missing_seed_posts = [
    post for post in posts
    if not post.get("_seed_key")
]
posts = [
    post for post in posts
    if post.get("_seed_key")
]
print(f"전체 조회 게시글: {len(posts) + len(missing_seed_posts)}개")
print(f"seed_key 누락 게시글: {len(missing_seed_posts)}개")
print(f"최종 평가 게시글: {len(posts)}개")
# --------------------------------------------------
# 6. 게시글과 댓글을 검색 문서로 변환
# --------------------------------------------------
documents = []
for post in posts:
    post_id = str(post["_id"])
    seed_key = post["_seed_key"]
    title = str(post.get("title", ""))
    body = str(post.get("body", ""))
    tags = post.get("tags", [])
    if not isinstance(tags, list):
        tags = []
    tag_text = ", ".join(str(tag) for tag in tags)
    # 게시글 문서
    documents.append({
        "post_id": post_id,
        "seed_key": seed_key,
        "record_type": "post",
        "record_index": 0,
        "title": title,
        "tags": tag_text,
        "body": body,
        "author": post.get("author"),
        "created_at": post.get("created_at")
    })
    # 댓글 문서
    comments = post.get("comments") or []
    for comment_index, comment in enumerate(comments):
        if not isinstance(comment, dict):
            continue
        documents.append({
            "post_id": post_id,
            "seed_key": seed_key,
            "record_type": "comment",
            "record_index": comment_index,
            "title": title,
            "tags": tag_text,
            "body": str(comment.get("body", "")),
            "author": post.get("author"),
            "created_at": post.get("created_at"),
            "comment_author": comment.get("author"),
            "comment_created_at": comment.get("created_at")
        })

print(f"전체 검색 문서: {len(documents)}개")
print("게시글:", sum(d["record_type"] == "post" for d in documents))
print("댓글:", sum(d["record_type"] == "comment" for d in documents))


# --------------------------------------------------
# 7. 정답 데이터 검증
# --------------------------------------------------

available_seed_keys = {
    document["seed_key"]
    for document in documents
}

for question in questions:
    relevant_keys = set(question["relevant_seed_keys"])
    missing_keys = relevant_keys - available_seed_keys

    if missing_keys:
        raise ValueError(
            f"{question['id']} 정답 게시글이 MongoDB에 없습니다: "
            f"{missing_keys}"
        )
# --------------------------------------------------
# 8. 문서 구조 단위 분리
# --------------------------------------------------
def parse_structure_units(body):
    """
    본문을 문단과 코드 블록 단위로 분리한다.
    코드 블록 내부의 빈 줄은 분리 기준으로 사용하지 않는다.
    """
    units = []
    lines = body.splitlines()
    paragraph_lines = []
    code_lines = []
    in_code_block = False
    def flush_paragraph():
        nonlocal paragraph_lines
        text = "\n".join(paragraph_lines).strip()
        if text:
            units.append({
                "structure_type": "paragraph",
                "text": text
            })
        paragraph_lines = []
    def flush_code():
        nonlocal code_lines
        text = "\n".join(code_lines).strip()
        if text:
            units.append({
                "structure_type": "code_block",
                "text": text
            })
        code_lines = []
    for line in lines:
        if line.strip().startswith("```"):
            if not in_code_block:
                flush_paragraph()
                in_code_block = True
                code_lines = [line]
            else:
                code_lines.append(line)
                flush_code()
                in_code_block = False
            continue
        if in_code_block:
            code_lines.append(line)
        elif line.strip():
            paragraph_lines.append(line)
        else:
            flush_paragraph()
    if in_code_block:
        flush_code()
    flush_paragraph()
    return units
# --------------------------------------------------
# 9. KURE-v3 토큰 수 계산
# --------------------------------------------------
def count_tokens(text):
    response = kure_client.embeddings.create(
        model=MODEL,
        input=[text],
        extra_body={
            "input_type": "document"
        }
    )
    if response.usage is None:
        raise RuntimeError(
            "KURE API 응답에 usage 정보가 없습니다."
        )
    return response.usage.prompt_tokens

# --------------------------------------------------
# 10-1. KURE-v3 임베딩 생성
# --------------------------------------------------
def embed_kure(texts, input_type, batch_size=8):
    """
    KURE-v3 임베딩 생성
    texts: 임베딩할 텍스트 목록
    input_type: document 또는 query
    batch_size: 한 번에 API에 전달할 텍스트 개수
    """
    if input_type not in ("document", "query"):
        raise ValueError(
            "input_type은 document 또는 query여야 합니다."
        )
    if not texts:
        raise ValueError("임베딩할 텍스트가 없습니다.")
    all_vectors = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        response = kure_client.embeddings.create(
            model=MODEL,
            input=batch,
            extra_body={
                "input_type": input_type
            }
        )
        # API 응답 순서에 맞춰 벡터 정렬
        batch_data = sorted(
            response.data,
            key=lambda item: item.index
        )
        if len(batch_data) != len(batch):
            raise RuntimeError(
                "요청한 텍스트 수와 응답 벡터 수가 다릅니다."
            )
        batch_vectors = [
            item.embedding
            for item in batch_data
        ]
        all_vectors.extend(batch_vectors)
        print(
            f"[KURE 임베딩] "
            f"{min(start + batch_size, len(texts))}/{len(texts)}"
        )
    vectors = np.asarray(
        all_vectors,
        dtype=np.float32
    )
    if vectors.shape != (
        len(texts),
        EMBEDDING_DIMENSION
    ):
        raise ValueError(
            f"임베딩 차원이 올바르지 않습니다: {vectors.shape}"
        )
    return vectors
# --------------------------------------------------
# 10-2. 임베딩 입력 텍스트 생성
# -------------------------------------------------
def prepare_chunk_text(chunk):
    return (
        f"title: {chunk['title']} | "
        f"tags: {chunk['tags']} | "
        f"text: {chunk['chunk_text']}"
    )
# --------------------------------------------------
# 11. 구조 단위 기반 청킹
# --------------------------------------------------
def create_chunks(documents, config):
    chunks = []
    target_size = config["target_size"]
    max_size = config["max_size"]
    for doc_index, document in enumerate(documents, start=1):
        units = parse_structure_units(document["body"])
        if not units:
            continue
        current_units = []
        current_tokens = 0
        chunk_index = 0
        def make_chunk_text(selected_units):
            return "\n\n".join(
                unit["text"]
                for unit in selected_units
            )
        def get_token_count(selected_units):
            temporary_chunk = {
                **document,
                "chunk_text": make_chunk_text(selected_units)
            }
            return count_tokens(
                prepare_chunk_text(temporary_chunk)
            )
        def save_chunk(selected_units, token_count):
            nonlocal chunk_index
            if not selected_units:
                return
            chunk = {
                **document,
                "chunk_index": chunk_index,
                "chunk_text": make_chunk_text(selected_units),
                "structure_types": [
                    unit["structure_type"]
                    for unit in selected_units
                ],
                "token_count": token_count
            }
            if token_count > max_size:
                raise RuntimeError(
                    f"저장할 청크가 max_size를 초과했습니다: "
                    f"{document['seed_key']} / {token_count} tokens"
                )
            chunks.append(chunk)
            chunk_index += 1
        for unit in units:
            candidate_units = current_units + [unit]
            candidate_tokens = get_token_count(candidate_units)
            if candidate_tokens > max_size:
                if current_units:
                    save_chunk(
                        current_units,
                        current_tokens
                    )
                    current_units = []
                    current_tokens = 0
                    single_tokens = get_token_count([unit])
                else:
                    single_tokens = candidate_tokens
                if single_tokens > max_size:
                    raise ValueError(
                        f"단일 구조 단위가 max_size를 초과합니다. "
                        f"seed_key={document['seed_key']}, "
                        f"record_type={document['record_type']}, "
                        f"record_index={document['record_index']}, "
                        f"structure_type={unit['structure_type']}, "
                        f"tokens={single_tokens}, "
                        f"max_size={max_size}"
                    )
                current_units = [unit]
                current_tokens = single_tokens
            else:
                current_units = candidate_units
                current_tokens = candidate_tokens
            if current_units and current_tokens >= target_size:
                save_chunk(current_units, current_tokens)
                current_units = []
                current_tokens = 0
        if current_units:
            save_chunk(current_units, current_tokens)
        if doc_index % 10 == 0 or doc_index == len(documents):
            print(
                f"[청킹 진행] {doc_index}/{len(documents)}개 문서 | "
                f"생성 청크 {len(chunks)}개",
                flush=True
            )
    return chunks
# --------------------------------------------------
# 13. 코사인 유사도 계산
# --------------------------------------------------
def calculate_cosine_similarity(query_vectors, document_vectors):
    query_norms = np.linalg.norm(
        query_vectors,
        axis=1,
        keepdims=True
    )
    document_norms = np.linalg.norm(
        document_vectors,
        axis=1,
        keepdims=True
    )
    if np.any(query_norms == 0):
        raise ValueError("0인 질문 임베딩 벡터가 있습니다.")

    if np.any(document_norms == 0):
        raise ValueError("0인 문서 임베딩 벡터가 있습니다.")

    return (
        query_vectors / query_norms
    ) @ (
        document_vectors / document_norms
    ).T
# --------------------------------------------------
# 14. seed_key 기준 검색 결과 중복 제거
# --------------------------------------------------
def get_top5_results(scores, chunks, question, config_name, top_k=5):
    if len(scores) != len(chunks):
        raise ValueError(
            "유사도 점수 개수와 청크 개수가 다릅니다."
        )
    best_by_seed = {}
    for index, chunk in enumerate(chunks):
        seed_key = chunk["seed_key"]
        score = float(scores[index])
        current = best_by_seed.get(seed_key)
        if current is None or score > current["similarity"]:
            best_by_seed[seed_key] = {
                "seed_key": seed_key,
                "post_id": chunk["post_id"],
                "title": chunk["title"],
                "record_type": chunk["record_type"],
                "record_index": chunk["record_index"],
                "chunk_index": chunk["chunk_index"],
                "similarity": score
            }
    ranked = sorted(
        best_by_seed.values(),
        key=lambda item: item["similarity"],
        reverse=True
    )
    results = []
    for rank, item in enumerate(ranked[:top_k], start=1):
        results.append({
            "config": config_name,
            "question_id": question["id"],
            "question": question["question"],
            "rank": rank,
            "seed_key": item["seed_key"],
            "post_id": item["post_id"],
            "title": item["title"],
            "matched_record_type": item["record_type"],
            "matched_record_index": item["record_index"],
            "matched_chunk_index": item["chunk_index"],
            "similarity": item["similarity"],
            "is_relevant": (
                item["seed_key"]
                in question["relevant_seed_keys"]
            )
        })
    return results
# --------------------------------------------------
# 15. 평가 지표 계산
# --------------------------------------------------
def calculate_metrics(results, relevant_seed_keys, top_k=5):
    relevant_set = set(relevant_seed_keys)
    if not relevant_set:
        raise ValueError("정답 게시글이 없는 질문입니다.")
    ranked_keys = [
        item["seed_key"]
        for item in results[:top_k]
    ]
    retrieved_relevant = set(ranked_keys) & relevant_set
    recall = len(retrieved_relevant) / len(relevant_set)
    reciprocal_rank = 0.0
    for rank, seed_key in enumerate(ranked_keys, start=1):
        if seed_key in relevant_set:
            reciprocal_rank = 1.0 / rank
            break
    dcg = 0.0
    for rank, seed_key in enumerate(ranked_keys, start=1):
        relevance = int(seed_key in relevant_set)
        dcg += relevance / np.log2(rank + 1)
    ideal_relevant_count = min(len(relevant_set), top_k)
    idcg = sum(
        1.0 / np.log2(rank + 1)
        for rank in range(1, ideal_relevant_count + 1)
    )
    ndcg = dcg / idcg if idcg > 0 else 0.0
    return {
        "recall_at_5": recall,
        "mrr_at_5": reciprocal_rank,
        "ndcg_at_5": ndcg,
        "relevant_count": len(relevant_set),
        "retrieved_relevant_count": len(retrieved_relevant)
    }
# --------------------------------------------------
# 16. A/B/C 청크 크기 비교 실험
# --------------------------------------------------
all_question_metrics = []
all_search_results = []
all_chunk_statistics = []
for config_name, config in CHUNK_CONFIGS.items():
    print("\n" + "=" * 60)
    print(f"청크 설정 {config_name} 실험 시작")
    print("=" * 60)
    print(
        f"Target={config['target_size']}, "
        f"Max={config['max_size']}, "
        f"Overlap={config['overlap']}"
    )
    chunks = create_chunks(
        documents=documents,
        config=config
    )
    if not chunks:
        raise RuntimeError(
            f"{config_name} 설정에서 생성된 청크가 없습니다."
        )
    chunk_token_counts = [
        chunk["token_count"]
        for chunk in chunks
    ]
    post_chunk_count = sum(
        chunk["record_type"] == "post"
        for chunk in chunks
    )
    comment_chunk_count = sum(
        chunk["record_type"] == "comment"
        for chunk in chunks
    )
    print(f"원본 검색 문서: {len(documents)}개")
    print(f"생성 청크: {len(chunks)}개")
    print(f"게시글 청크: {post_chunk_count}개")
    print(f"댓글 청크: {comment_chunk_count}개")
    print(f"평균 토큰: {np.mean(chunk_token_counts):.2f}")
    print(f"중앙값 토큰: {np.median(chunk_token_counts):.2f}")
    print(f"최대 토큰: {np.max(chunk_token_counts)}")
    all_chunk_statistics.append({
        "config": config_name,
        "target_size": config["target_size"],
        "max_size": config["max_size"],
        "overlap": config["overlap"],
        "document_count": len(documents),
        "chunk_count": len(chunks),
        "post_chunk_count": post_chunk_count,
        "comment_chunk_count": comment_chunk_count,
        "avg_tokens": float(np.mean(chunk_token_counts)),
        "median_tokens": float(np.median(chunk_token_counts)),
        "max_tokens": int(np.max(chunk_token_counts)),
        "min_tokens": int(np.min(chunk_token_counts))
    })
    # 청크 임베딩
    chunk_texts = [
        prepare_chunk_text(chunk)
        for chunk in chunks
    ]
    query_texts = [
        question["question"]
        for question in questions
    ]
    print(f"\n[{config_name}] 청크 임베딩 시작")
    document_vectors = embed_kure(
        chunk_texts,
        input_type="document"
    )
    print(f"[{config_name}] 질문 임베딩 시작")
    query_vectors = embed_kure(
        query_texts,
        input_type="query"
    )
    similarity_matrix = calculate_cosine_similarity(
        query_vectors,
        document_vectors
    )
    for question_index, question in enumerate(questions):
        scores = similarity_matrix[question_index]
        top_results = get_top5_results(
            scores=scores,
            chunks=chunks,
            question=question,
            config_name=config_name,
            top_k=5
        )
        metrics = calculate_metrics(
            results=top_results,
            relevant_seed_keys=question["relevant_seed_keys"],
            top_k=5
        )
        all_search_results.extend(top_results)
        all_question_metrics.append({
            "config": config_name,
            "target_size": config["target_size"],
            "max_size": config["max_size"],
            "question_id": question["id"],
            "question": question["question"],
            **metrics
        })
        print(
            f"{config_name} | {question['id']} | "
            f"Recall@5={metrics['recall_at_5']:.3f} | "
            f"MRR@5={metrics['mrr_at_5']:.3f} | "
            f"nDCG@5={metrics['ndcg_at_5']:.3f}"
        )
# --------------------------------------------------
# 17. 결과 저장
# --------------------------------------------------
question_metrics_df = pd.DataFrame(all_question_metrics)
question_metrics_df.to_csv(
    OUTPUT_DIR / "question_metrics.csv",
    index=False,
    encoding="utf-8-sig"
)
search_results_df = pd.DataFrame(all_search_results)
search_results_df.to_csv(
    OUTPUT_DIR / "top5_search_results.csv",
    index=False,
    encoding="utf-8-sig"
)
chunk_statistics_df = pd.DataFrame(all_chunk_statistics)
chunk_statistics_df.to_csv(
    OUTPUT_DIR / "chunk_statistics.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 18. A/B/C 평균 성능 비교
# --------------------------------------------------
comparison_df = (
    question_metrics_df
    .groupby(
        ["config", "target_size", "max_size"]
    )
    .agg(
        question_count=("question_id", "count"),
        recall_at_5=("recall_at_5", "mean"),
        mrr_at_5=("mrr_at_5", "mean"),
        ndcg_at_5=("ndcg_at_5", "mean")
    )
    .reset_index()
)
comparison_df = comparison_df.merge(
    chunk_statistics_df,
    on=["config", "target_size", "max_size"],
    how="left"
)
comparison_df.to_csv(
    OUTPUT_DIR / "chunk_size_comparison.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 19. 최종 결과 출력
# --------------------------------------------------
print("\n" + "=" * 70)
print("A/B/C 청크 크기 비교 결과")
print("=" * 70)
print(
    comparison_df[
        [
            "config",
            "target_size",
            "max_size",
            "chunk_count",
            "avg_tokens",
            "median_tokens",
            "max_tokens",
            "recall_at_5",
            "mrr_at_5",
            "ndcg_at_5"
        ]
    ].to_string(index=False)
)
print("\n결과 저장 위치:")
print(OUTPUT_DIR)
print("\n저장된 파일:")
print("- chunk_size_comparison.csv")
print("- chunk_statistics.csv")
print("- question_metrics.csv")
print("- top5_search_results.csv")
