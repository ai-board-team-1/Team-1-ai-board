"""게시글을 검색용 조각(chunk)으로 나누고, embedding해서 Chroma에 저장하고 검색한다."""
import chromadb
from openai import OpenAI

from db import db  # import할 때 .env도 읽는다

EMBED_MODEL = "text-embedding-3-large"
CHUNK_SIZE = 500
OVERLAP = 50
THRESHOLD = 0.35
N_CHUNKS = 8
K_POSTS = 3

openai_client = OpenAI()
chroma = chromadb.PersistentClient(path="chroma_db")


def chunk_text(text, size, overlap):
    """글자 수로 자른다. 다음 조각은 앞 조각의 끝 overlap자를 다시 담는다."""
    step = size - overlap
    return [text[i:i + size] for i in range(0, len(text) - overlap, step)]


def split_text(text, size, overlap):
    """빈 줄로 문단을 나누고 size를 넘기 전까지 이어 붙인다. size보다 긴 문단만 글자 수로 자른다."""
    chunks, buf = [], ""
    for para in text.split("\n\n"):
        if len(para) > size:
            if buf:
                chunks.append(buf)
                buf = ""
            chunks += chunk_text(para, size, overlap)
        elif buf and len(buf) + 2 + len(para) > size:
            chunks.append(buf)
            buf = para
        else:
            buf = f"{buf}\n\n{para}" if buf else para
    if buf:
        chunks.append(buf)
    return chunks


def post_to_chunks(post, size=CHUNK_SIZE, overlap=OVERLAP):
    """본문과 댓글 묶음을 따로 자르고, 조각마다 제목·태그 한 줄과 꼬리표를 붙인다."""
    head = f"제목: {post['title']} / 태그: {', '.join(post['tags'])}"
    comments = "\n\n".join(f"{c['author']}: {c['body']}" for c in post["comments"])
    chunks = []
    for kind, text in [("body", post["body"]), ("comment", comments)]:
        for seq, piece in enumerate(split_text(text, size, overlap)):
            chunks.append({
                "id": f"{post['_id']}-{kind}-{seq}",
                "text": f"{head}\n{piece}",
                "meta": {"post_id": post["_id"], "seq": seq, "kind": kind},
            })
    return chunks


def embed(texts):
    """여러 글을 한 번에 embedding한다. 결과는 넣은 순서대로 돌아온다."""
    vectors = []
    for i in range(0, len(texts), 100):  # 요청 하나에 너무 많이 넣지 않게 100개씩 보낸다
        res = openai_client.embeddings.create(model=EMBED_MODEL, input=texts[i:i + 100])
        vectors += [d.embedding for d in res.data]
    return vectors


def build_index(size=CHUNK_SIZE, overlap=OVERLAP, name="chunks"):
    """모든 글을 다시 나누고 embedding해서 Chroma 컬렉션을 새로 만든다."""
    chunks = [c for post in db.posts.find() for c in post_to_chunks(post, size, overlap)]
    if name in [col.name for col in chroma.list_collections()]:
        chroma.delete_collection(name)  # 다시 실행해도 조각이 두 번 들어가지 않게 지우고 만든다
    # Chroma의 기본 거리는 코사인이 아니라서 지정한다
    col = chroma.create_collection(name, configuration={"hnsw": {"space": "cosine"}})
    col.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        embeddings=embed([c["text"] for c in chunks]),
        metadatas=[c["meta"] for c in chunks],
    )
    return col


def search(question_vector, k=3, name="chunks"):
    """질문 벡터와 가까운 조각 k개를 돌려준다. Chroma는 거리(1 - 유사도)를 주므로 유사도로 바꾼다."""
    res = chroma.get_collection(name).query(query_embeddings=[question_vector], n_results=k)
    return [
        {"text": text, **meta, "score": 1 - dist}
        for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])
    ]


def retrieve(question, threshold=THRESHOLD, n_chunks=N_CHUNKS, k_posts=K_POSTS):
    """질문과 가까운 조각을 찾는다. 임계값 미만은 버리고, 점수 높은 글 k_posts개의 조각만 남긴다."""
    hits = [h for h in search(embed([question])[0], k=n_chunks) if h["score"] >= threshold]
    keep = list(dict.fromkeys(h["post_id"] for h in hits))[:k_posts]
    return [h for h in hits if h["post_id"] in keep]


def index_post(post):
    """글 하나의 조각을 지우고 다시 넣는다. 글 저장과 댓글 추가 직후에 부른다."""
    chunks = post_to_chunks(post)
    if not chunks:
        return
    vectors = embed([c["text"] for c in chunks])  # 실패해도 예전 색인이 남도록 embed를 먼저 끝낸다
    col = chroma.get_or_create_collection("chunks", configuration={"hnsw": {"space": "cosine"}})
    col.delete(where={"post_id": post["_id"]})
    col.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        embeddings=vectors,
        metadatas=[c["meta"] for c in chunks],
    )
