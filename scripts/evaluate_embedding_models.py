import os
import sys
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from google import genai
from google.genai import types
from openai import OpenAI
from google.genai import errors
#-------------------------------------------------
# 1. 프로젝트 경로 및 환경변수
# -------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
load_dotenv(ROOT_DIR / ".env")
from database import posts_collection
QUESTIONS_PATH = ROOT_DIR / "data" / "questions.json"
OUTPUT_DIR = (
    ROOT_DIR
    / "results"
    / "embedding_evaluation"
)
OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True
)
# --------------------------------------------------
# 2. API 클라이언트
# --------------------------------------------------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
KURE_API_KEY = os.getenv("KURE_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError(
        "GEMINI_API_KEY가 설정되지 않았습니다."
    )
if not KURE_API_KEY:
    raise ValueError(
        "KURE_API_KEY가 설정되지 않았습니다."
    )
gemini_client = genai.Client(
    api_key=GEMINI_API_KEY
)
kure_client = OpenAI(
    base_url="https://kure.kullm.ai/api/v1",
    api_key=KURE_API_KEY
)
# --------------------------------------------------
# 3. 임베딩 모델 설정
# --------------------------------------------------
MODELS = {
    "gemini-embedding-001": {
        "dimension": 3072
    },
    "gemini-embedding-2": {
        "dimension": 3072
    },
    "kure-v3-20261016": {
        "dimension": 2048
    }
}
# --------------------------------------------------
# 4. 평가 질문 불러오기
# --------------------------------------------------
with open(
    QUESTIONS_PATH,
    "r",
    encoding="utf-8"
) as file:
    questions = json.load(file)
if not questions:
    raise ValueError(
        "평가 질문이 없습니다."
    )
print(
    f"평가 질문: {len(questions)}개"
)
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
    raise ValueError(
        "MongoDB에 게시글이 없습니다."
    )
print(
    f"전체 조회 게시글: {len(posts)}개"
)
# Seed 데이터만 평가 대상으로 사용
missing_seed_posts = [
    post
    for post in posts
    if not post.get("_seed_key")
]
posts = [
    post
    for post in posts
    if post.get("_seed_key")
]
print(
    f"seed_key 누락으로 제외한 게시글: "
    f"{len(missing_seed_posts)}개"
)
print(
    f"최종 평가 게시글: {len(posts)}개"
)
for post in missing_seed_posts:
    print(
        "제외:",
        post.get("title"),
        str(post["_id"])
    )
# --------------------------------------------------
# 6. 게시글과 댓글을 독립 검색 문서로 변환
# --------------------------------------------------
documents = []
for post in posts:
    post_id = str(post["_id"])
    seed_key = post.get("_seed_key")
    if not seed_key:
        raise ValueError(
            f"seed_key가 없는 게시글: {post_id}"
        )
    title = str(
        post.get("title", "")
    )
    body = str(
        post.get("body", "")
    )
    tags = post.get("tags", [])
    if not isinstance(tags, list):
        tags = []
    tag_text = ", ".join(
        str(tag)
        for tag in tags
    )
    # 게시글 본문을 독립 검색 문서로 저장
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
    # 댓글을 각각 독립 검색 문서로 저장
    comments = post.get("comments") or []
    for comment_index, comment in enumerate(comments):
        if not isinstance(comment, dict):
            continue
        comment_body = str(
            comment.get("body", "")
        )
        documents.append({
            "post_id": post_id,
            "seed_key": seed_key,
            "record_type": "comment",
            "record_index": comment_index,
            "title": title,
            "tags": tag_text,
            "body": comment_body,
            "author": post.get("author"),
            "created_at": post.get("created_at"),
            "comment_author": comment.get("author"),
            "comment_created_at": comment.get("created_at")
        })
post_document_count = sum(
    document["record_type"] == "post"
    for document in documents
)
comment_document_count = sum(
    document["record_type"] == "comment"
    for document in documents
)
print("\n===== 검색 문서 구성 =====")
print(f"게시글 문서: {post_document_count}개")
print(f"댓글 문서: {comment_document_count}개")
print(f"전체 검색 문서: {len(documents)}개")
if not documents:
    raise ValueError(
        "평가할 검색 문서가 없습니다."
    )
# --------------------------------------------------
# 7. 모델별 문서 입력 형식
# --------------------------------------------------
def prepare_document_text(document, model):
    title = document["title"]
    tags = document["tags"]
    body = document["body"]
    if model == "gemini-embedding-2":
        return (
            f"title: {title or 'none'} | "
            f"text: tags: {tags} | {body}"
        )
    return (
        f"title: {title} | "
        f"tags: {tags} | "
        f"text: {body}"
    )
def prepare_query_text(question, model):
    if model == "gemini-embedding-2":
        return (
            f"task: search result | "
            f"query: {question}"
        )
    return question
# --------------------------------------------------
# 8. Gemini Embedding 001
# --------------------------------------------------
def embed_gemini_001(texts, task_type):
    vectors = []
    batch_size = 16
    for start in range(
        0,
        len(texts),
        batch_size
    ):
        batch = texts[
            start:start + batch_size
        ]
        for attempt in range(6):
            try:
                response = gemini_client.models.embed_content(
                    model="gemini-embedding-001",
                    contents=batch,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=3072
                    )
                )
                break
            except errors.ClientError as error:
                if error.code != 429:
                    raise
                if attempt == 5:
                    raise
                wait_seconds = min(
                    10 * (2 ** attempt),
                    60
                )
                print(
                    f"Gemini API 요청 한도 초과. "
                    f"{wait_seconds}초 후 재시도 "
                    f"({attempt + 1}/6)"
                )
                time.sleep(wait_seconds)
        if len(response.embeddings) != len(batch):
            raise RuntimeError(
                "Gemini 001 임베딩 개수가 일치하지 않습니다."
            )
        for embedding in response.embeddings:
            vectors.append(
                embedding.values
            )
        print(
            f"Gemini 001 진행: "
            f"{min(start + batch_size, len(texts))}"
            f"/{len(texts)}"
        )
        time.sleep(1.0)
    return np.asarray(
        vectors,
        dtype=np.float32
    )    
# --------------------------------------------------
# 9. Gemini Embedding 2
# --------------------------------------------------
def embed_gemini_2(texts):
    vectors = []
    for index, text in enumerate(texts):
        response = gemini_client.models.embed_content(
            model="gemini-embedding-2",
            contents=text,
            config=types.EmbedContentConfig(
                output_dimensionality=3072
            )
        )
        vectors.append(
            response.embeddings[0].values
        )
        if (index + 1) % 10 == 0 or index + 1 == len(texts):
            print(
                f"Gemini 2 진행: "
                f"{index + 1}/{len(texts)}"
            )
        time.sleep(0.2)
    return np.asarray(
        vectors,
        dtype=np.float32
    )
# --------------------------------------------------
# 10. KURE-v3
# --------------------------------------------------
def embed_kure(texts, input_type):
    vectors = []
    batch_size = 8
    for start in range(
        0,
        len(texts),
        batch_size
    ):
        batch = texts[
            start:start + batch_size
        ]
        response = kure_client.embeddings.create(
            model="kure-v3-20261016",
            input=batch,
            extra_body={
                "input_type": input_type
            }
        )
        if len(response.data) != len(batch):
            raise RuntimeError(
                "KURE 임베딩 개수가 일치하지 않습니다."
            )
        vectors.extend(
            item.embedding
            for item in response.data
        )
        print(
            f"KURE-v3 진행: "
            f"{min(start + batch_size, len(texts))}"
            f"/{len(texts)}"
        )
        time.sleep(0.2)
    return np.asarray(
        vectors,
        dtype=np.float32
    )
# --------------------------------------------------
# 11. 모델별 임베딩 생성
# --------------------------------------------------
def create_embeddings(model, documents, questions):
    document_texts = [
        prepare_document_text(
            document,
            model
        )
        for document in documents
    ]
    query_texts = [
        prepare_query_text(
            item["question"],
            model
        )
        for item in questions
    ]
    print(
        f"\n[{model}] 문서 임베딩 시작"
    )
    if model == "gemini-embedding-001":
        document_vectors = embed_gemini_001(
            document_texts,
            task_type="RETRIEVAL_DOCUMENT"
        )
        print(
            f"[{model}] 질문 임베딩 시작"
        )
        query_vectors = embed_gemini_001(
            query_texts,
            task_type="RETRIEVAL_QUERY"
        )
    elif model == "gemini-embedding-2":
        document_vectors = embed_gemini_2(
            document_texts
        )
        print(
            f"[{model}] 질문 임베딩 시작"
        )
        query_vectors = embed_gemini_2(
            query_texts
        )
    elif model == "kure-v3-20261016":
        document_vectors = embed_kure(
            document_texts,
            input_type="document"
        )
        print(
            f"[{model}] 질문 임베딩 시작"
        )
        query_vectors = embed_kure(
            query_texts,
            input_type="query"
        )
    else:
        raise ValueError(
            f"지원하지 않는 모델: {model}"
        )
    expected_dimension = MODELS[model]["dimension"]
    if document_vectors.shape != (
        len(document_texts),
        expected_dimension
    ):
        raise ValueError(
            f"{model} 문서 벡터 shape 오류: "
            f"{document_vectors.shape}"
        )
    if query_vectors.shape != (
        len(questions),
        expected_dimension
    ):
        raise ValueError(
            f"{model} 질문 벡터 shape 오류: "
            f"{query_vectors.shape}"
        )
    print(
        f"[{model}] 문서 벡터:",
        document_vectors.shape
    )
    print(
        f"[{model}] 질문 벡터:",
        query_vectors.shape
    )
    return document_vectors, query_vectors
# --------------------------------------------------
# 12. 코사인 유사도 계산
# --------------------------------------------------
def calculate_cosine_similarity(
    query_vectors,
    document_vectors
):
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
        raise ValueError(
            "0인 질문 임베딩 벡터가 있습니다."
        )
    if np.any(document_norms == 0):
        raise ValueError(
            "0인 문서 임베딩 벡터가 있습니다."
        )
    query_normalized = (
        query_vectors / query_norms
    )
    document_normalized = (
        document_vectors / document_norms
    )
    return (
        query_normalized
        @ document_normalized.T
    )
# --------------------------------------------------
# 13. seed_key 기준 검색 결과 중복 제거
# --------------------------------------------------
def get_top5_results(
    scores,
    documents,
    question,
    model,
    top_k=5
):
    if len(scores) != len(documents):
        raise ValueError(
            "유사도 점수 개수와 검색 문서 개수가 다릅니다."
        )
    best_by_seed = {}
    for index, document in enumerate(documents):
        seed_key = document["seed_key"]
        score = float(
            scores[index]
        )
        current = best_by_seed.get(seed_key)
        if (
            current is None
            or score > current["similarity"]
        ):
            best_by_seed[seed_key] = {
                "seed_key": seed_key,
                "post_id": document["post_id"],
                "title": document["title"],
                "record_type": document["record_type"],
                "record_index": document["record_index"],
                "similarity": score
            }
    ranked = sorted(
        best_by_seed.values(),
        key=lambda item: item["similarity"],
        reverse=True
    )
    results = []
    for rank, item in enumerate(
        ranked[:top_k],
        start=1
    ):
        results.append({
            "model": model,
            "question_id": question["id"],
            "question": question["question"],
            "rank": rank,
            "seed_key": item["seed_key"],
            "post_id": item["post_id"],
            "title": item["title"],
            "matched_record_type": item["record_type"],
            "matched_record_index": item["record_index"],
            "similarity": item["similarity"],
            "is_relevant": (
                item["seed_key"]
                in question["relevant_seed_keys"]
            )
        })
    return results
# --------------------------------------------------
# 14. 검색 평가 지표 계산
# --------------------------------------------------
def calculate_metrics(
    results,
    relevant_seed_keys,
    top_k=5
):
    relevant_set = set(
        relevant_seed_keys
    )
    if not relevant_set:
        raise ValueError(
            "평가 질문에 relevant_seed_keys가 없습니다."
        )
    ranked_keys = [
        item["seed_key"]
        for item in results[:top_k]
    ]
    # Recall@5
    retrieved_relevant = (
        set(ranked_keys)
        & relevant_set
    )
    recall = (
        len(retrieved_relevant)
        / len(relevant_set)
    )
    # MRR@5
    reciprocal_rank = 0.0
    for rank, seed_key in enumerate(
        ranked_keys,
        start=1
    ):
        if seed_key in relevant_set:
            reciprocal_rank = 1.0 / rank
            break
    # nDCG@5
    dcg = 0.0
    for rank, seed_key in enumerate(
        ranked_keys,
        start=1
    ):
        relevance = int(
            seed_key in relevant_set
        )
        dcg += (
            relevance
            / np.log2(rank + 1)
        )
    ideal_relevant_count = min(
        len(relevant_set),
        top_k
    )
    idcg = sum(
        1.0 / np.log2(rank + 1)
        for rank in range(
            1,
            ideal_relevant_count + 1
        )
    )
    ndcg = (
        dcg / idcg
        if idcg > 0
        else 0.0
    )
    return {
        "recall_at_5": recall,
        "mrr_at_5": reciprocal_rank,
        "ndcg_at_5": ndcg,
        "relevant_count": len(relevant_set),
        "retrieved_relevant_count": len(
            retrieved_relevant
        )
    }
# --------------------------------------------------
# 15. 평가 정답 데이터 검증
# --------------------------------------------------
available_seed_keys = {
    document["seed_key"]
    for document in documents
}
for question in questions:
    if "relevant_seed_keys" not in question:
        raise ValueError(
            f"{question.get('id')}에 "
            "relevant_seed_keys가 없습니다."
        )
    relevant_keys = set(
        question["relevant_seed_keys"]
    )
    if not relevant_keys:
        raise ValueError(
            f"{question['id']}의 정답 게시글이 없습니다."
        )
    missing_keys = (
        relevant_keys - available_seed_keys
    )
    if missing_keys:
        raise ValueError(
            f"{question['id']} 정답 게시글이 "
            f"MongoDB에 없습니다: {missing_keys}"
        )
# --------------------------------------------------
# 16. 세 임베딩 모델 검색 평가
# --------------------------------------------------
all_search_results = []
all_question_metrics = []
for model in MODELS:
    print("\n" + "=" * 60)
    print(f"모델 평가 시작: {model}")
    print("=" * 60)
    # 1) 모델별 임베딩 생성
    document_vectors, query_vectors = create_embeddings(
        model=model,
        documents=documents,
        questions=questions
    )
    # 2) 코사인 유사도 계산
    similarity_matrix = calculate_cosine_similarity(
        query_vectors,
        document_vectors
    )
    # 3) 질문별 검색 및 평가
    for question_index, question in enumerate(questions):
        scores = similarity_matrix[question_index]
        top_results = get_top5_results(
            scores=scores,
            documents=documents,
            question=question,
            model=model,
            top_k=5
        )
        metrics = calculate_metrics(
            results=top_results,
            relevant_seed_keys=question["relevant_seed_keys"],
            top_k=5
        )
        all_search_results.extend(
            top_results
        )
        all_question_metrics.append({
            "model": model,
            "question_id": question["id"],
            "question": question["question"],
            **metrics
        })
        print(
            f"{question['id']} | "
            f"Recall@5={metrics['recall_at_5']:.3f} | "
            f"MRR@5={metrics['mrr_at_5']:.3f} | "
            f"nDCG@5={metrics['ndcg_at_5']:.3f}"
        )
    print(
        f"\n[{model}] 검색 평가 완료"
    )
# --------------------------------------------------
# 17. 질문별 평가 결과 저장
# --------------------------------------------------
question_metrics_df = pd.DataFrame(
    all_question_metrics
)
question_metrics_df.to_csv(
    OUTPUT_DIR / "question_metrics.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 18. Top-5 검색 결과 저장
# --------------------------------------------------
search_results_df = pd.DataFrame(
    all_search_results
)
search_results_df.to_csv(
    OUTPUT_DIR / "top5_search_results.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 19. 모델별 평균 평가 결과 저장
# --------------------------------------------------
model_comparison = (
    question_metrics_df
    .groupby("model")
    .agg(
        question_count=("question_id", "count"),
        recall_at_5=("recall_at_5", "mean"),
        mrr_at_5=("mrr_at_5", "mean"),
        ndcg_at_5=("ndcg_at_5", "mean")
    )
    .reset_index()
)
model_comparison.to_csv(
    OUTPUT_DIR / "model_comparison.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 20. 최종 결과 출력
# --------------------------------------------------
print("\n" + "=" * 60)
print("최종 임베딩 모델별 검색 평가 결과")
print("=" * 60)
print(
    model_comparison.to_string(
        index=False
    )
)
print("\n===== 결과 저장 =====")
print(
    f"저장 경로: {OUTPUT_DIR}"
)
print(
    "- model_comparison.csv"
)
print(
    "- question_metrics.csv"
)
print(
    "- top5_search_results.csv"
)
