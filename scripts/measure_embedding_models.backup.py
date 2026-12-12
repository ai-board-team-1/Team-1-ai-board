import os
import sys
import time
from pathlib import Path
from collections import defaultdict
import pandas as pd
import matplotlib.pyplot as plt
from dotenv import load_dotenv
from google import genai
from google.genai import types
from openai import OpenAI
# 프로젝트 루트 경로 추가
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
load_dotenv()
from database import posts_collection
# --------------------------------------------------
# 1. API 클라이언트
# --------------------------------------------------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
KURE_API_KEY = os.getenv("KURE_API_KEY")
if not GEMINI_API_KEY:
    raise ValueError("GEMINI_API_KEY가 설정되지 않았습니다.")
if not KURE_API_KEY:
    raise ValueError("KURE_API_KEY가 설정되지 않았습니다.")
gemini_client = genai.Client(api_key=GEMINI_API_KEY)
kure_client = OpenAI(
    base_url="https://kure.kullm.ai/api/v1",
    api_key=KURE_API_KEY
)
# --------------------------------------------------
# 2. 모델 설정
# --------------------------------------------------
MODELS = {
    "gemini-embedding-001": {
        "dimension": 3072,
        "max_tokens": 2048
    },
    "gemini-embedding-2": {
        "dimension": 3072,
        "max_tokens": 8192
    },
    "kure-v3-20261016": {
        "dimension": 2048,
        "max_tokens": 8192
    }
}
# --------------------------------------------------
# 3. MongoDB 데이터 조회
# --------------------------------------------------
posts = list(
    posts_collection.find(
        {},
        {
            "title": 1,
            "body": 1,
            "tags": 1,
            "comments": 1,
            "_seed_key": 1
        }
    )
)
if not posts:
    raise ValueError("MongoDB에 게시글이 없습니다.")
print(f"조회된 게시글: {len(posts)}개")
# --------------------------------------------------
# 4. 게시글과 댓글을 임베딩 문서로 변환
# --------------------------------------------------
documents = []
for post in posts:
    post_id = str(post["_id"])
    seed_key = post.get("_seed_key")
    title = post.get("title", "")
    tags = post.get("tags", [])
    body = post.get("body", "")
    tag_text = ", ".join(tags)
    # 게시글 임베딩 입력
    post_text = (
        f"title: {title} | "
        f"tags: {tag_text} | "
        f"text: {body}"
    )
    documents.append({
        "post_id": post_id,
        "seed_key": seed_key,
        "record_type": "post",
        "record_index": 0,
        "title": title,
        "raw_body_char_count": len(body),
        "title_char_count": len(title),
        "tags_char_count": len(tag_text),
        "embedding_text": post_text
    })
    # 댓글별로 별도 문서 생성
    for comment_index, comment in enumerate(
        post.get("comments", [])
    ):
        comment_body = comment.get("body", "")
        comment_text = (
            f"title: {title} | "
            f"tags: {tag_text} | "
            f"text: {comment_body}"
        )
        documents.append({
            "post_id": post_id,
            "seed_key": seed_key,
            "record_type": "comment",
            "record_index": comment_index,
            "title": title,
            "raw_body_char_count": len(comment_body),
            "title_char_count": len(title),
            "tags_char_count": len(tag_text),
            "embedding_text": comment_text
        })
print(f"전체 임베딩 대상: {len(documents)}개")
print(
    "게시글:",
    sum(d["record_type"] == "post" for d in documents)
)
print(
    "댓글:",
    sum(d["record_type"] == "comment" for d in documents)
)
# --------------------------------------------------
# 5. 데이터 길이 측정
# --------------------------------------------------
for document in documents:
    text = document["embedding_text"]
    document["embedding_text_char_count"] = len(text)
    document["whitespace_word_count"] = len(text.split())
# --------------------------------------------------
# 6. Gemini 입력 토큰 수 및 출력 차원 측정
# --------------------------------------------------
def get_gemini_token_count(embedding, model, text):
    statistics = getattr(embedding, "statistics", None)
    token_count = getattr(
        statistics,
        "token_count",
        None
    )
    # 응답에 token_count가 없을 때 별도 측정
    if token_count is None:
        result = gemini_client.models.count_tokens(
            model=model,
            contents=text
        )
        token_count = result.total_tokens
    return int(token_count)

def measure_gemini_001(documents):
    model = "gemini-embedding-001"
    results = []
    # 여러 텍스트를 한 요청으로 처리
    batch_size = 16
    for start in range(0, len(documents), batch_size):
        batch = documents[start:start + batch_size]
        texts = [
            document["embedding_text"]
            for document in batch
        ]
        try:
            response = gemini_client.models.embed_content(
                model=model,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_DOCUMENT",
                    output_dimensionality=3072
                )
            )
            for document, embedding in zip(
                batch,
                response.embeddings
            ):
                token_count = get_gemini_token_count(
                    embedding,
                    model,
                    document["embedding_text"]
                )
                results.append({
                    **document,
                    "model": model,
                    "token_count": token_count,
                    "embedding_dimension": len(embedding.values),
                    "status": "success",
                    "error": None
                })
        except Exception as error:
            for document in batch:
                results.append({
                    **document,
                    "model": model,
                    "token_count": None,
                    "embedding_dimension": None,
                    "status": "error",
                    "error": str(error)
                })
            print("Gemini 001 오류:", error)
        time.sleep(0.2)
    return results

def measure_gemini_2(documents):
    model = "gemini-embedding-2"
    results = []
    for document in documents:
        try:
            response = gemini_client.models.embed_content(
                model=model,
                contents=document["embedding_text"],
                config=types.EmbedContentConfig(
                    output_dimensionality=3072
                )
            )
            embedding = response.embeddings[0]
            token_count = get_gemini_token_count(
                embedding,
                model,
                document["embedding_text"]
            )
            results.append({
                **document,
                "model": model,
                "token_count": token_count,
                "embedding_dimension": len(embedding.values),
                "status": "success",
                "error": None
            })
        except Exception as error:
            results.append({
                **document,
                "model": model,
                "token_count": None,
                "embedding_dimension": None,
                "status": "error",
                "error": str(error)
            })
            print("Gemini 2 오류:", error)
        time.sleep(0.2)
    return results
# --------------------------------------------------
# 7. KURE-v3 입력 토큰 수 및 출력 차원 측정
# --------------------------------------------------
def measure_kure(documents):
    model = "kure-v3-20261016"
    results = []
    for document in documents:
        try:
            response = kure_client.embeddings.create(
                model=model,
                input=document["embedding_text"],
                extra_body={
                    "input_type": "document"
                }
            )
            embedding = response.data[0].embedding
            token_count = response.usage.prompt_tokens
            results.append({
                **document,
                "model": model,
                "token_count": token_count,
                "embedding_dimension": len(embedding),
                "status": "success",
                "error": None
            })
        except Exception as error:
            results.append({
                **document,
                "model": model,
                "token_count": None,
                "embedding_dimension": None,
                "status": "error",
                "error": str(error)
            })
            print("KURE 오류:", error)
        time.sleep(0.2)
    return results
# --------------------------------------------------
# 8. 세 모델 실행
# --------------------------------------------------
all_results = []
print("\nGemini Embedding 001 측정 시작")
all_results.extend(
    measure_gemini_001(documents)
)
print("\nGemini Embedding 2 측정 시작")
all_results.extend(
    measure_gemini_2(documents)
)
print("\nKURE-v3 측정 시작")
all_results.extend(
    measure_kure(documents)
)
# --------------------------------------------------
# 9. 결과 저장
# --------------------------------------------------
OUTPUT_DIR = ROOT_DIR / "results" / "embedding_model_comparison"
OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True
)
df = pd.DataFrame(all_results)
df.to_csv(
    OUTPUT_DIR / "embedding_measurements.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 10. 데이터 길이 분포
# --------------------------------------------------
length_summary = (
    pd.DataFrame(documents)
    .groupby("record_type")
    .agg(
        count=("embedding_text_char_count", "count"),
        raw_body_avg_chars=("raw_body_char_count", "mean"),
        raw_body_median_chars=("raw_body_char_count", "median"),
        embedding_avg_chars=("embedding_text_char_count", "mean"),
        embedding_median_chars=("embedding_text_char_count", "median"),
        embedding_max_chars=("embedding_text_char_count", "max"),
        embedding_p90_chars=(
            "embedding_text_char_count",
            lambda x: x.quantile(0.90)
        ),
        embedding_p95_chars=(
            "embedding_text_char_count",
            lambda x: x.quantile(0.95)
        )
    )
    .reset_index()
)
length_summary.to_csv(
    OUTPUT_DIR / "content_length_distribution.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 11. 모델별 토큰 분포
# --------------------------------------------------
successful = df[df["status"] == "success"].copy()
token_summary = (
    successful
    .groupby(["model", "record_type"])
    .agg(
        count=("token_count", "count"),
        avg_tokens=("token_count", "mean"),
        median_tokens=("token_count", "median"),
        max_tokens=("token_count", "max"),
        p90_tokens=(
            "token_count",
            lambda x: x.quantile(0.90)
        ),
        p95_tokens=(
            "token_count",
            lambda x: x.quantile(0.95)
        )
    )
    .reset_index()
)

token_summary.to_csv(
    OUTPUT_DIR / "token_length_distribution.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 12. 모델별 출력 차원 및 처리 결과
# --------------------------------------------------
model_summary = (
    df
    .groupby("model")
    .agg(
        total=("model", "count"),
        success_count=(
            "status",
            lambda x: (x == "success").sum()
        ),
        error_count=(
            "status",
            lambda x: (x == "error").sum()
        ),
        dimensions=("embedding_dimension", "first"),
        avg_input_tokens=("token_count", "mean"),
        max_input_tokens=("token_count", "max")
    )
    .reset_index()
)

model_summary.to_csv(
    OUTPUT_DIR / "model_summary.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 13. 그래프
# --------------------------------------------------
# 문자 길이 분포
for record_type in ["post", "comment"]:
    subset = pd.DataFrame([
        d for d in documents
        if d["record_type"] == record_type
    ])
    plt.figure(figsize=(8, 5))
    plt.hist(
        subset["embedding_text_char_count"],
        bins=15
    )
    plt.title(f"{record_type} Embedding Text Length")
    plt.xlabel("Characters")
    plt.ylabel("Count")
    plt.tight_layout()
    plt.savefig(
        OUTPUT_DIR / f"{record_type}_character_distribution.png"
    )
    plt.close()

# 모델별 토큰 분포
for model in successful["model"].unique():
    subset = successful[
        successful["model"] == model
    ]
    plt.figure(figsize=(8, 5))
    for record_type in ["post", "comment"]:
        values = subset.loc[
            subset["record_type"] == record_type,
            "token_count"
        ]
        if not values.empty:
            plt.hist(
                values,
                bins=15,
                alpha=0.6,
                label=record_type
            )
    plt.title(f"{model} Token Distribution")
    plt.xlabel("Input Tokens")
    plt.ylabel("Count")
    plt.legend()
    plt.tight_layout()
    plt.savefig(
        OUTPUT_DIR / f"{model}_token_distribution.png"
    )
    plt.close()

# --------------------------------------------------
# 14. 결과 출력
# --------------------------------------------------
print("\n===== 데이터 길이 분포 =====")
print(length_summary.to_string(index=False))
print("\n===== 모델별 토큰 분포 =====")
print(token_summary.to_string(index=False))
print("\n===== 모델별 출력 차원 =====")
print(model_summary.to_string(index=False))
print("\n결과 저장 위치:")
print(OUTPUT_DIR)
