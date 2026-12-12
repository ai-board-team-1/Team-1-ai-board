import os
import sys
import re
import time
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
from dotenv import load_dotenv
from openai import OpenAI
# --------------------------------------------------
# 1. 프로젝트 설정
# --------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
load_dotenv(ROOT_DIR / ".env")
from database import posts_collection
KURE_API_KEY = os.getenv("KURE_API_KEY")
if not KURE_API_KEY:
    raise ValueError("KURE_API_KEY가 설정되지 않았습니다.")
kure_client = OpenAI(
    base_url="https://kure.kullm.ai/api/v1",
    api_key=KURE_API_KEY
)
MODEL = "kure-v3-20261016"
DIMENSION = 2048
# 문서별 토큰 수를 측정하기 위해 한 번에 하나씩 요청
BATCH_SIZE = 1
OUTPUT_DIR = (
    ROOT_DIR
    / "results"
    / "chunking_token_measurement"
)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
# --------------------------------------------------
# 2. MongoDB 게시글 조회
# --------------------------------------------------
posts = list(
    posts_collection.find(
        {"dataset_type": "chunking_test"},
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
    raise ValueError("청킹 실험 게시글이 없습니다.")
print(f"조회된 청킹 실험 게시글: {len(posts)}개")
# --------------------------------------------------
# 3. 게시글과 댓글을 임베딩 문서로 변환
# -------------------------------------------------
documents = []
for post in posts:
    post_id = str(post["_id"])
    seed_key = post.get("_seed_key")
    title = str(post.get("title", ""))
    body = str(post.get("body", ""))
    tags = post.get("tags", [])
    tag_text = ", ".join(tags) if isinstance(tags, list) else str(tags)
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
        "embedding_text": post_text
    })
    # 댓글별 독립 임베딩 문서
    for comment_index, comment in enumerate(
        post.get("comments", [])
    ):
        comment_body = str(comment.get("body", ""))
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
            "embedding_text": comment_text
        })
print("\n===== 전체 임베딩 문서 =====")
print("게시글:", sum(
    d["record_type"] == "post" for d in documents
))
print("댓글:", sum(
    d["record_type"] == "comment" for d in documents
))
print("전체:", len(documents))
# --------------------------------------------------
# 4. 게시글 본문을 구조 단위로 분리
# --------------------------------------------------
def split_body_into_units(body):
    """
    Markdown 본문을 다음 구조 단위로 분리한다.

    - 소제목 + 이어지는 문단
    - 소제목 + 이어지는 코드 블록
    - 일반 문단
    - 코드 블록
    - 독립 소제목

    빈 줄을 기준으로 문단을 구분한다.
    코드 블록은 시작 fence와 종료 fence를 기준으로 구분한다.
    """
    lines = body.splitlines()
    units = []
    pending_headings = []
    current_lines = []
    code_lines = []
    in_code_block = False
    code_fence = None
    def save_unit(lines_to_save, structure_type):
        text = "\n".join(lines_to_save).strip()
        if not text:
            return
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
        # 코드 블록 시작 또는 종료
        fence_match = re.match(r"^\s*(```+|~~~+)", line)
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
        if fence_match:
            flush_paragraph()
            in_code_block = True
            code_fence = fence_match.group(1)
            code_lines = [line]
            continue
        # Markdown 소제목
        if re.match(r"^\s{0,3}#{1,6}\s+", line):
            flush_paragraph()
            pending_headings.append(line)
            continue
        # 빈 줄: 문단 종료
        if not stripped:
            flush_paragraph()
            continue
        current_lines.append(line)
    # 마지막 문단 처리
    flush_paragraph()
    # 종료 fence가 없는 코드 블록 처리
    if code_lines:
        save_unit(
            pending_headings + code_lines,
            "code_block"
        )
    # 마지막에 남은 독립 소제목 처리
    elif pending_headings:
        save_unit(pending_headings, "heading")
    return units
# 구조 단위별 측정 문서 생성
structure_documents = []
for post in posts:
    post_id = str(post["_id"])
    title = str(post.get("title", ""))
    body = str(post.get("body", ""))
    tags = post.get("tags", [])
    tag_text = ", ".join(tags) if isinstance(tags, list) else str(tags)
    units = split_body_into_units(body)
    for unit_index, unit in enumerate(units):
        unit_text = unit["text"]
        embedding_text = (
            f"title: {title} | "
            f"tags: {tag_text} | "
            f"text: {unit_text}"
        )
        structure_documents.append({
            "post_id": post_id,
            "record_type": "structure_unit",
            "record_index": unit_index,
            "structure_type": unit["structure_type"],
            "title": title,
            "raw_body_char_count": len(unit_text),
            "embedding_text": embedding_text
        })
print("\n===== 구조 단위 분리 결과 =====")
print("구조 단위 전체:", len(structure_documents))
print(
    pd.DataFrame(structure_documents)
    .groupby("structure_type")
    .size()
    .to_string()
)
# --------------------------------------------------
# 5. 데이터 길이 측정
# --------------------------------------------------
all_documents = documents + structure_documents
for document in all_documents:
    text = document["embedding_text"]
    document["embedding_text_char_count"] = len(text)
    document["whitespace_word_count"] = len(text.split())
# --------------------------------------------------
# 6. KURE-v3 토큰 수 측정
# --------------------------------------------------
def measure_kure(target_documents):
    results = []
    for start in range(0, len(target_documents), BATCH_SIZE):
        batch = target_documents[start:start + BATCH_SIZE]
        texts = [
            document["embedding_text"]
            for document in batch
        ]
        try:
            response = kure_client.embeddings.create(
                model=MODEL,
                input=texts,
                extra_body={
                    "input_type": "document"
                }
            )
            if len(response.data) != len(batch):
                raise RuntimeError(
                    "요청 문서 수와 임베딩 응답 수가 다릅니다."
                )
            if response.usage is None:
                raise RuntimeError(
                    "API 응답에 usage 정보가 없습니다."
                )
            # BATCH_SIZE=1이므로 개별 문서의 토큰 수
            token_count = response.usage.prompt_tokens
            for document, embedding in zip(
                batch,
                response.data
            ):
                results.append({
                    **document,
                    "model": MODEL,
                    "embedding_dimension": len(
                        embedding.embedding
                    ),
                    "embedding_token_count": token_count,
                    "status": "success",
                    "error": None
                })
            print(
                f"처리 완료: "
                f"{min(start + BATCH_SIZE, len(target_documents))}"
                f"/{len(target_documents)}"
                f" | 토큰 수: {token_count}"
            )
        except Exception as error:
            for document in batch:
                results.append({
                    **document,
                    "model": MODEL,
                    "embedding_dimension": None,
                    "embedding_token_count": None,
                    "status": "error",
                    "error": str(error)
                })
            print("KURE 오류:", error)
        time.sleep(0.2)
    return results
# --------------------------------------------------
# 7. 임베딩 측정 실행
# --------------------------------------------------
print("\n===== 게시글 및 댓글 측정 시작 =====")
document_results = measure_kure(documents)
print("\n===== 게시글 구조 단위 측정 시작 =====")
structure_results = measure_kure(structure_documents)
all_results = document_results + structure_results
df = pd.DataFrame(all_results)
# --------------------------------------------------
# 8. 전체 측정 결과 저장
# --------------------------------------------------
df.to_csv(
    OUTPUT_DIR / "embedding_measurements.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 9. 문자 길이 분포
# --------------------------------------------------
length_summary = (
    pd.DataFrame(all_documents)
    .groupby("record_type")
    .agg(
        count=("embedding_text_char_count", "count"),
        raw_body_avg_chars=("raw_body_char_count", "mean"),
        raw_body_median_chars=("raw_body_char_count", "median"),
        raw_body_max_chars=("raw_body_char_count", "max"),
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
# 10. 문서별 토큰 수 통계
# --------------------------------------------------
successful = df[df["status"] == "success"].copy()
token_summary = (
    successful
    .groupby("record_type")
    .agg(
        count=("embedding_token_count", "count"),
        avg_tokens=("embedding_token_count", "mean"),
        median_tokens=("embedding_token_count", "median"),
        p90_tokens=(
            "embedding_token_count",
            lambda x: x.quantile(0.90)
        ),
        p95_tokens=(
            "embedding_token_count",
            lambda x: x.quantile(0.95)
        ),
        max_tokens=("embedding_token_count", "max")
    )
    .reset_index()
)
token_summary.to_csv(
    OUTPUT_DIR / "token_count_distribution.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 11. 구조 단위별 토큰 수 통계
# --------------------------------------------------
structure_successful = successful[
    successful["record_type"] == "structure_unit"
]
structure_summary = (
    structure_successful
    .groupby("structure_type")
    .agg(
        count=("embedding_token_count", "count"),
        avg_tokens=("embedding_token_count", "mean"),
        median_tokens=("embedding_token_count", "median"),
        p90_tokens=(
            "embedding_token_count",
            lambda x: x.quantile(0.90)
        ),
        p95_tokens=(
            "embedding_token_count",
            lambda x: x.quantile(0.95)
        ),
        max_tokens=("embedding_token_count", "max")
    )
    .reset_index()
)
structure_summary.to_csv(
    OUTPUT_DIR / "structure_token_distribution.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 12. 문자 길이 분포 그래프
# --------------------------------------------------
for record_type in ["post", "comment", "structure_unit"]:
    subset = pd.DataFrame([
        d for d in all_documents
        if d["record_type"] == record_type
    ])
    if subset.empty:
        continue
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
# --------------------------------------------------
# 13. 모델 처리 결과
# --------------------------------------------------
successful = df[df["status"] == "success"]
model_summary = pd.DataFrame([{
    "model": MODEL,
    "total": len(df),
    "success_count": len(successful),
    "error_count": len(df) - len(successful),
    "dimensions": (
        successful["embedding_dimension"].iloc[0]
        if not successful.empty else None
    )
}])
model_summary.to_csv(
    OUTPUT_DIR / "model_summary.csv",
    index=False,
    encoding="utf-8-sig"
)
# --------------------------------------------------
# 14. 결과 출력
# --------------------------------------------------
print("\n===== 데이터 길이 분포 =====")
print(length_summary.to_string(index=False))
print("\n===== 문서별 토큰 수 분포 =====")
print(token_summary.to_string(index=False))
print("\n===== 구조 단위별 토큰 수 분포 =====")
print(structure_summary.to_string(index=False))
print("\n===== 모델 처리 결과 =====")
print(model_summary.to_string(index=False))
print("\n결과 저장 위치:")
print(OUTPUT_DIR)
