import numpy as np
from database import chunks_collection
from document import create_query_embedding
# --------------------------------------------------
# 1. 검색 설정
# --------------------------------------------------
TOP_K = 5
DEBUG_TOP_N = 20
SIMILARITY_METRICS = ("cosine", "dot", "euclidean")
# --------------------------------------------------
# 2. MongoDB에서 문서 벡터 조회
# --------------------------------------------------
def load_chunks():
    chunks = list(
        chunks_collection.find(
            {"embedding": {"$exists": True}},
            {
                "embedding": 1,
                "title": 1,
                "chunk_text": 1,
                "post_id": 1,
                "record_type": 1,
                "seed_key": 1,
            }
        )
    )
    # 검색에 포함하지 않을 테스트 데이터
    test_contents = {
        "a",
        "aa",
        "ㅁ",
        "ㅁㅁ",
        "댓글 작성 API 테스트입니다."
    }
    # 테스트 데이터 제외
    chunks = [
        chunk for chunk in chunks
        if (
            chunk.get("seed_key") is not None
            and (chunk.get("title") or "").strip() != "a"
            and (chunk.get("chunk_text") or "").strip()
            not in test_contents
        )
    ]
    if not chunks:
        print("검색 가능한 청크가 없습니다.")
        return chunks
    print(f"검색 가능한 청크 수: {len(chunks)}")
    return chunks
# --------------------------------------------------
# 3. 유사도 계산
# --------------------------------------------------
def calculate_similarities(query_vector, chunks, metric="cosine"):
    document_vectors = np.asarray(
        [chunk["embedding"] for chunk in chunks],
        dtype=np.float64
    )

    if metric == "cosine":
        query_norm = np.linalg.norm(query_vector)
        document_norms = np.linalg.norm(
            document_vectors,
            axis=1
        )
        if query_norm == 0 or np.any(document_norms == 0):
            raise ValueError("길이가 0인 벡터가 있습니다.")
        return (
            document_vectors @ query_vector
        ) / (document_norms * query_norm)

    if metric == "dot":
        return document_vectors @ query_vector

    if metric == "euclidean":
        return np.linalg.norm(
            document_vectors - query_vector,
            axis=1
        )

    raise ValueError(f"지원하지 않는 유사도 방식입니다: {metric}")

# --------------------------------------------------
# 4. Top-k 검색
# --------------------------------------------------
def search_top_k(
    chunks,
    similarities,
    k=TOP_K,
    higher_is_better=True
):
    if higher_is_better:
        ranked_indices = np.argsort(similarities)[::-1]
    else:
        ranked_indices = np.argsort(similarities)
    selected_indices = ranked_indices[:k]
    return [
        {
            "chunk": chunks[index],
            "score": float(similarities[index])
        }
        for index in selected_indices
    ]

# --------------------------------------------------
# 5. 유사도 방식별 비교
# --------------------------------------------------
def compare_similarities(query_vector, chunks, k=TOP_K):
    results = {}
    for metric in SIMILARITY_METRICS:
        scores = calculate_similarities(
            query_vector,
            chunks,
            metric=metric
        )
        results[metric] = search_top_k(
            chunks,
            scores,
            k=k,
            higher_is_better=(metric != "euclidean")
        )
    return results

def print_score_table(query, chunks, scores, n=DEBUG_TOP_N):
    print(f"\n===== 코사인 점수 상위 {n}개 =====")
    print(f"질문: {query}")
    order = np.argsort(scores)[::-1][:n]
    for rank, index in enumerate(order, start=1):
        chunk = chunks[index]
        text = (chunk.get("chunk_text") or "").replace("\n", " ")
        print(
            f"{rank:2d} | {scores[index]:.6f} | "
            f"{chunk.get('title')} | {chunk.get('record_type')} | "
            f"{chunk.get('post_id')} | {text[:100]}"
        )

# --------------------------------------------------
# 6. 유사도 방식별 비교 출력
# --------------------------------------------------
def print_metric_comparison(query, results):
    print(f"\n===== 유사도 방식별 Top-{TOP_K} 비교 =====")
    print(f"질문: {query}")
    for metric in SIMILARITY_METRICS:
        print(f"\n[{metric}]")
        for rank, result in enumerate(results[metric], start=1):
            chunk = result["chunk"]
            print(
                f"{rank}위 | 점수 {result['score']:.6f} | "
                f"{chunk.get('title')} | "
                f"{chunk.get('post_id')} | "
                f"{chunk.get('record_type')}"
            )

# --------------------------------------------------
# 7. 실행
# --------------------------------------------------
def main():
    query = input("검색 질문을 입력하세요: ").strip()
    if not query:
        raise ValueError("검색 질문을 입력해야 합니다.")
    # 질문 임베딩 생성
    query_vector = create_query_embedding(query)
    chunks = load_chunks()
    if not chunks:
        print("검색할 청크가 없습니다.")
        return
    # 유사도 방식별 비교
    results = compare_similarities(query_vector, chunks)
    cosine_scores = calculate_similarities(
        query_vector,
        chunks,
        metric="cosine"
    )
    print_score_table(query, chunks, cosine_scores)
    print_metric_comparison(query, results)

if __name__ == "__main__":
    main()