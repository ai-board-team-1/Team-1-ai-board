import numpy as np
from database import chunks_collection
from document import create_query_embedding
# --------------------------------------------------
# 1. 검색 설정
# --------------------------------------------------
TOP_K = 5
TOP_P = 0.9
TEMPERATURE = 1.0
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
            (chunk.get("title") or "").strip() != "a"
            and (chunk.get("chunk_text") or "").strip()
            not in test_contents
        )
    ]
    if not chunks:
        raise RuntimeError("검색 가능한 임베딩이 없습니다.")
    print(f"검색 가능한 청크 수: {len(chunks)}")
    return chunks
# --------------------------------------------------
# 3. 코사인 유사도 계산
# --------------------------------------------------
def calculate_similarities(query_vector, chunks):
    document_vectors = np.asarray(
        [chunk["embedding"] for chunk in chunks],
        dtype=np.float64
    )
    query_norm = np.linalg.norm(query_vector)
    document_norms = np.linalg.norm(
        document_vectors,
        axis=1
    )
    if query_norm == 0 or np.any(document_norms == 0):
        raise ValueError("길이가 0인 벡터가 있습니다.")
    similarities = (
        document_vectors @ query_vector
    ) / (document_norms * query_norm)
    return similarities
# --------------------------------------------------
# 4. Top-k 검색
# --------------------------------------------------
def search_top_k(chunks, similarities, k=TOP_K):
    ranked_indices = np.argsort(similarities)[::-1]
    selected_indices = ranked_indices[:k]
    return [
        {
            "chunk": chunks[index],
            "score": float(similarities[index])
        }
        for index in selected_indices
    ]
# --------------------------------------------------
# 5. Top-p 검색
# --------------------------------------------------
def search_top_p(
    chunks,
    similarities,
    p=TOP_P,
    temperature=TEMPERATURE
):
    if not 0 < p <= 1:
        raise ValueError("p는 0 초과 1 이하여야 합니다.")
    if temperature <= 0:
        raise ValueError("temperature는 0보다 커야 합니다.")
    # 유사도 순위 내림차순 정렬
    ranked_indices = np.argsort(similarities)[::-1]
    # Softmax 계산
    sorted_scores = similarities[ranked_indices]
    scaled_scores = sorted_scores / temperature
    exp_scores = np.exp(
        scaled_scores - np.max(scaled_scores)
    )
    probabilities = exp_scores / np.sum(exp_scores)
    # 누적 확률 계산
    cumulative_probabilities = np.cumsum(probabilities)
    # 누적 확률이 p에 처음 도달하는 위치
    cutoff = np.searchsorted(
        cumulative_probabilities,
        p,
        side="left"
    )
    # 임계값에 도달한 청크까지 포함
    selected_indices = ranked_indices[:cutoff + 1]
    return [
    {
        "chunk": chunks[index],
        "score": float(similarities[index]),
        "probability": float(probabilities[rank])
    }
    for rank, index in enumerate(selected_indices)
]
# --------------------------------------------------
# 6. 검색 결과 출력
# --------------------------------------------------
def print_results(title, results):
    print(f"\n===== {title} =====")
    print(f"검색된 청크 수: {len(results)}")
    for rank, result in enumerate(results, start=1):
        chunk = result["chunk"]
        print(f"\n[{rank}위]")
        print("제목:", chunk.get("title"))
        print("유사도:", round(result["score"], 6))
        if "probability" in result:
            print("Softmax 확률:", round(result["probability"], 6))
        print("게시글 ID:", chunk.get("post_id"))
        print("유형:", chunk.get("record_type"))
        print("내용:", chunk.get("chunk_text"))
# --------------------------------------------------
# 7. 실행
# --------------------------------------------------
def main():
    query = input("검색 질문을 입력하세요: ").strip()
    if not query:
        raise ValueError("검색 질문을 입력해야 합니다.")
    # 질문 임베딩 생성
    query_vector = create_query_embedding(query)    # MongoDB 청크 조회
    chunks = load_chunks()
    # 유사도 계산
    similarities = calculate_similarities(
        query_vector,
        chunks
    )
    # Top-k 검색
    top_k_results = search_top_k(
        chunks,
        similarities
    )
    # Top-p 검색
    top_p_results = search_top_p(
        chunks,
        similarities
    )
    # 결과 출력
    print_results("Top-k 검색 결과", top_k_results)
    print_results("Top-p 검색 결과", top_p_results)
if __name__ == "__main__":
    main()