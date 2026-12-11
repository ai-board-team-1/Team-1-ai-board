# 모든 게시글을 임베딩해서 Chroma에 저장하는 스크립트입니다. 실행: python app/index.py
from db import db
from services.rag import collection, index_posts

BATCH_SIZE = 10  # Gemini에 한 번에 보낼 글 개수

posts = list(db.posts.find())
for start in range(0, len(posts), BATCH_SIZE):
    index_posts(posts[start:start + BATCH_SIZE])

# MongoDB에서 지워진 글의 청크는 Chroma에서도 지웁니다.
post_ids = {str(post["_id"]) for post in posts}
saved = collection.get(include=["metadatas"])
deleted_ids = [
    chunk_id for chunk_id, metadata in zip(saved["ids"], saved["metadatas"])
    if metadata.get("post_id") not in post_ids
]
if deleted_ids:
    collection.delete(ids=deleted_ids)

print(f"게시글 {len(posts)}개를 청크 {collection.count()}개로 저장했습니다.")
