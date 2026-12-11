from pathlib import Path

import chromadb
from dotenv import load_dotenv
from google import genai
from google.genai import types

from db import db

load_dotenv()  # .env 파일의 GEMINI_API_KEY를 환경 변수로 읽어 옵니다.

EMBEDDING_MODEL = "gemini-embedding-2"

# 벡터를 프로젝트 폴더의 chroma_db에 저장합니다. 지워도 python app/index.py로 다시 만들 수 있습니다.
CHROMA_PATH = Path(__file__).parents[2] / "chroma_db"
collection = chromadb.PersistentClient(path=CHROMA_PATH).get_or_create_collection(
    "posts",
    embedding_function=None,  # Chroma의 기본 모델 대신 Gemini로 만든 벡터를 직접 넣습니다.
    configuration={"hnsw": {"space": "cosine"}},  # 벡터의 방향이 비슷할수록 가까운 글로 봅니다.
)


def make_document(post):
    # 글 하나와 댓글을 임베딩할 문자열 하나로 합칩니다. Q&A는 답이 댓글에 있어서 댓글도 넣습니다.
    lines = [f"제목: {post['title']}"]
    if post.get("tags"):
        lines.append(f"태그: {', '.join(post['tags'])}")
    lines.append(f"본문: {post['content']}")

    # 댓글은 먼저 쓴 것부터 넣습니다.
    comments = list(db.comments.find({"post_id": post["_id"]}).sort("_id", 1))
    if comments:
        lines.append("댓글:")
        lines.extend(f"- {comment['content']}" for comment in comments)
    return "\n".join(lines)


def embed(texts):
    # 문자열마다 벡터를 하나씩 만듭니다. Content로 감싸지 않으면 전체가 벡터 하나로 합쳐집니다.
    client = genai.Client(http_options={"timeout": 30_000})  # 최대 30초 기다립니다.
    result = client.models.embed_content(
        model=EMBEDDING_MODEL,
        contents=[types.Content(parts=[types.Part(text=text)]) for text in texts],
    )
    return [embedding.values for embedding in result.embeddings]


def index_posts(posts):
    # 글을 임베딩해서 Chroma에 저장합니다. 같은 id가 이미 있으면 덮어씁니다.
    documents = [make_document(post) for post in posts]
    # "title: ... | text: ..."는 이 모델이 검색될 문서에 권장하는 형식입니다.
    texts = [f"title: {post['title']} | text: {document}" for post, document in zip(posts, documents)]
    collection.upsert(
        ids=[str(post["_id"]) for post in posts],
        embeddings=embed(texts),
        documents=documents,
        metadatas=[{"title": post["title"]} for post in posts],
    )


def search_posts(question, count=3):
    # 질문과 뜻이 가까운 글을 가까운 순서대로 찾습니다. 관련 글이 없어도 항상 count개를 돌려줍니다.
    # "task: ... | query: ..."는 이 모델이 검색 질문에 권장하는 형식입니다.
    vectors = embed([f"task: search result | query: {question}"])
    result = collection.query(query_embeddings=vectors, n_results=count)
    # Chroma는 질문 여러 개를 한 번에 받을 수 있어서, 첫 번째 질문의 결과([0])만 꺼냅니다.
    return [
        {"id": post_id, "title": metadata["title"], "document": document, "distance": distance}
        for post_id, metadata, document, distance in zip(
            result["ids"][0], result["metadatas"][0], result["documents"][0], result["distances"][0]
        )
    ]
