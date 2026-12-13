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
