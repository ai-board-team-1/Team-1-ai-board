import rag
from rag import chunk_text, post_to_chunks, split_text


def test_chunk_text_overlap():
    # 10자씩, 3자 겹침: 0, 7, 14에서 시작하고 마지막 조각이 글 끝까지 덮는다
    assert chunk_text("a" * 20, 10, 3) == ["a" * 10, "a" * 10, "a" * 6]


def test_split_text_merges_paragraphs():
    text = "가" * 4 + "\n\n" + "나" * 4 + "\n\n" + "다" * 4
    # 가+나는 4+2+4=10자로 size 안에 들어가고, 다는 넘쳐서 새 조각이 된다
    assert split_text(text, 10, 0) == ["가" * 4 + "\n\n" + "나" * 4, "다" * 4]


def test_split_text_cuts_long_paragraph():
    text = "짧은 문단\n\n" + "긴" * 25
    assert split_text(text, 10, 0) == ["짧은 문단", "긴" * 10, "긴" * 10, "긴" * 5]


def test_post_to_chunks():
    post = {
        "_id": 7, "title": "제목", "tags": ["RAG", "임베딩"], "body": "본문",
        "comments": [{"author": "a", "body": "첫 댓글"}, {"author": "b", "body": "둘째"}],
    }
    chunks = post_to_chunks(post, 100, 10)
    assert [c["id"] for c in chunks] == ["7-body-0", "7-comment-0"]
    assert chunks[0]["text"] == "제목: 제목 / 태그: RAG, 임베딩\n본문"
    assert chunks[1]["text"].endswith("a: 첫 댓글\n\nb: 둘째")
    assert chunks[1]["meta"] == {"post_id": 7, "seq": 0, "kind": "comment"}


def test_post_without_comments_has_no_comment_chunk():
    post = {"_id": 1, "title": "t", "tags": [], "body": "b", "comments": []}
    assert [c["meta"]["kind"] for c in post_to_chunks(post)] == ["body"]


def test_retrieve_drops_below_threshold_and_keeps_top_posts(monkeypatch):
    hits = [
        {"post_id": 27, "score": 0.9, "text": "a", "kind": "body", "seq": 0},
        {"post_id": 27, "score": 0.8, "text": "b", "kind": "body", "seq": 1},
        {"post_id": 8, "score": 0.5, "text": "c", "kind": "comment", "seq": 0},
        {"post_id": 12, "score": 0.4, "text": "d", "kind": "body", "seq": 0},
        {"post_id": 17, "score": 0.35, "text": "e", "kind": "body", "seq": 0},
        {"post_id": 16, "score": 0.2, "text": "f", "kind": "body", "seq": 0},
    ]
    # search만 바꾸면 embed가 실제 OpenAI를 부르므로 둘 다 가짜로 바꾼다
    monkeypatch.setattr(rag, "embed", lambda texts: [[0.0]])
    monkeypatch.setattr(rag, "search", lambda vector, k: hits[:k])
    result = rag.retrieve("질문")
    # 0.2는 임계값 미만, 17번은 글 3개 제한에서 밀린다
    assert [h["post_id"] for h in result] == [27, 27, 8, 12]


def test_retrieve_embeds_question_and_passes_n_chunks(monkeypatch):
    seen = {}

    def fake_embed(texts):
        seen["texts"] = texts
        return [[1.0, 2.0]]

    def fake_search(vector, k):
        seen["vector"], seen["k"] = vector, k
        return []

    monkeypatch.setattr(rag, "embed", fake_embed)
    monkeypatch.setattr(rag, "search", fake_search)
    assert rag.retrieve("질문", n_chunks=3) == []
    assert seen == {"texts": ["질문"], "vector": [1.0, 2.0], "k": 3}
