"""모든 게시글을 조각으로 나누고 embedding해서 chroma_db/에 저장한다. seed.py 다음에 실행한다."""
from rag import CHUNK_SIZE, OVERLAP, build_index

col = build_index()
kinds = [m["kind"] for m in col.get(include=["metadatas"])["metadatas"]]
print(f"조각 {col.count()}개 저장 (본문 {kinds.count('body')}, 댓글 {kinds.count('comment')}), "
      f"크기 {CHUNK_SIZE}자, overlap {OVERLAP}자")
