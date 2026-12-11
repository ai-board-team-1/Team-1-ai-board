# 모든 게시글을 임베딩해서 Chroma에 저장하는 스크립트입니다. 실행: python app/index.py
from db import db
from services.rag import collection, index_posts

BATCH_SIZE = 10  # Gemini에 한 번에 보낼 글 개수

posts = list(db.posts.find())
for start in range(0, len(posts), BATCH_SIZE):
    index_posts(posts[start:start + BATCH_SIZE])

# MongoDB에서 지워진 글은 Chroma에서도 지웁니다.
post_ids = {str(post["_id"]) for post in posts}
deleted_ids = [post_id for post_id in collection.get(include=[])["ids"] if post_id not in post_ids]
if deleted_ids:
    collection.delete(ids=deleted_ids)

print(f"Chroma에 게시글 {collection.count()}개가 저장되어 있습니다.")
