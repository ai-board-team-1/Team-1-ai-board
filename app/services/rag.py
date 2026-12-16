import re
from pathlib import Path

import chromadb
from dotenv import load_dotenv
from google import genai
from google.genai import types

from db import db

load_dotenv()  # .env 파일의 GEMINI_API_KEY를 환경 변수로 읽어 옵니다.

EMBEDDING_MODEL = "gemini-embedding-2"
# 아래 값은 docs/chunking-experiment.md의 실험으로 정했습니다.
CHUNKING = False  # False면 글을 나누지 않고 글 하나를 청크 하나로 저장합니다. 바꾸면 index.py를 다시 실행하세요.
MAX_CHUNK = 1000  # 이 글자 수를 넘는 글이나 문단만 나눕니다.
SENTENCE_CHUNK = 300  # 긴 문단은 문장을 이 글자 수까지 묶습니다.
OVERLAP = 100  # 긴 문장을 글자 수로 자를 때만 앞 조각과 겹칩니다.
# 거리가 이보다 작으면 중복 글로 봅니다. 더미 글로 몇 개만 재 본 값이라 데이터가 늘면 다시 정하세요.
# 같은 글 0.02, 같은 질문을 바꿔 쓴 글 0.12, 같은 주제의 다른 글 0.15, 상관없는 글 0.3 정도였습니다.
DUPLICATE_DISTANCE = 0.15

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


def split_paragraph(paragraph):
    # 빈 줄 없이 긴 문단을 문장 단위로 묶습니다. 문장은 마침표, 물음표, 느낌표나 줄바꿈에서 끝난다고 봅니다.
    chunks = [""]
    for sentence in re.split(r"(?<=[.?!])\s+|\n+", paragraph):
        # 문장 하나가 너무 길면 글자 수로 자르고 조금씩 겹칩니다. 짧은 문장은 그대로 조각 하나입니다.
        for start in range(0, max(len(sentence) - OVERLAP, 1), SENTENCE_CHUNK - OVERLAP):
            piece = sentence[start:start + SENTENCE_CHUNK]
            if len(chunks[-1]) + 1 + len(piece) > SENTENCE_CHUNK:
                chunks.append(piece)
            else:
                chunks[-1] = f"{chunks[-1]} {piece}".strip()
    return chunks


def split_document(title, document):
    # 청킹을 껐거나 짧은 글이면 그대로 청크 하나로 씁니다.
    if not CHUNKING or len(document) <= MAX_CHUNK:
        return [document]

    # 긴 글은 빈 줄을 기준으로 문단마다 나눕니다. 그래도 긴 문단은 문장 단위로 나눕니다.
    chunks = []
    for paragraph in document.split("\n\n"):
        chunks += [paragraph] if len(paragraph) <= MAX_CHUNK else split_paragraph(paragraph)
    chunks = [chunk.strip() for chunk in chunks if chunk.strip()]

    # 첫 청크에는 제목이 이미 있습니다. 나머지에도 제목을 붙여 어느 글의 내용인지 알 수 있게 합니다.
    return [chunks[0]] + [f"제목: {title}\n{chunk}" for chunk in chunks[1:]]


def index_posts(posts):
    # 글을 청크로 나누고 임베딩해서 Chroma에 저장합니다.
    ids, texts, documents, metadatas = [], [], [], []
    for post in posts:
        post_id = str(post["_id"])
        date = post["_id"].generation_time.astimezone().strftime("%Y-%m-%d")  # _id에 든 작성 시각
        for number, chunk in enumerate(split_document(post["title"], make_document(post))):
            ids.append(f"{post_id}-{number}")
            # "title: ... | text: ..."는 이 모델이 검색될 문서에 권장하는 형식입니다.
            texts.append(f"title: {post['title']} | text: {chunk}")
            documents.append(chunk)
            metadatas.append({"post_id": post_id, "title": post["title"], "date": date})
    embeddings = embed(texts)

    # 글이 짧아져 청크가 줄어들 수 있으니 예전 청크를 먼저 지웁니다. 임베딩이 실패하면 여기까지 오지 않습니다.
    collection.delete(where={"post_id": {"$in": [str(post["_id"]) for post in posts]}})
    collection.add(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)


def find_similar_posts(title, content, count=3, exclude_post_id=None):
    # 새 글과 뜻이 가까운 기존 글을 가까운 순서대로 count개 찾습니다. 중복 글 탐지에 씁니다.
    # exclude_post_id: 결과에서 뺄 글입니다. 이미 올린 글을 고칠 때 자기 자신이 중복으로 나오지 않게 합니다.
    # 새 글도 저장된 글과 같은 형식으로 임베딩해야 글끼리 공정하게 비교됩니다.
    vectors = embed([f"title: {title} | text: 제목: {title}\n본문: {content}"])
    # 청크를 나누면 한 글이 여러 번 나오므로 넉넉히 찾은 뒤 글마다 가장 가까운 청크 하나만 남깁니다.
    where = {"post_id": {"$ne": exclude_post_id}} if exclude_post_id else None
    result = collection.query(query_embeddings=vectors, n_results=min(count * 5, collection.count()) or 1, where=where)
    similar = {}
    for metadata, distance in zip(result["metadatas"][0], result["distances"][0]):
        if metadata["post_id"] not in similar:  # 가까운 순서로 오므로 처음 나온 청크가 가장 가깝습니다.
            similar[metadata["post_id"]] = {**metadata, "distance": distance, "duplicate": distance < DUPLICATE_DISTANCE}
    return list(similar.values())[:count]


def delete_post_chunks(post_id):
    # 글 하나의 청크를 모두 지웁니다. 임베딩은 부르지 않습니다.
    collection.delete(where={"post_id": str(post_id)})


def search_posts(question, count=3):
    # 질문과 뜻이 가까운 청크를 가까운 순서대로 찾습니다. 관련 글이 없어도 항상 count개를 돌려줍니다.
    # 긴 글은 청크가 여러 개라 같은 글이 두 번 이상 나올 수 있습니다.
    # "task: ... | query: ..."는 이 모델이 검색 질문에 권장하는 형식입니다.
    vectors = embed([f"task: search result | query: {question}"])
    result = collection.query(query_embeddings=vectors, n_results=count)
    # Chroma는 질문 여러 개를 한 번에 받을 수 있어서, 첫 번째 질문의 결과([0])만 꺼냅니다.
    return [
        {**metadata, "document": document, "distance": distance}  # metadata: post_id, title, date
        for metadata, document, distance in zip(
            result["metadatas"][0], result["documents"][0], result["distances"][0]
        )
    ]
