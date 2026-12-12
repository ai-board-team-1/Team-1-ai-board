# 게시글 임베딩 흐름

`python app/index.py`를 실행하면 MongoDB의 게시글을 청크로 나누고 임베딩해서 Chroma에 저장합니다.

```mermaid
flowchart TD
    Start(["python app/index.py 실행"]) --> Fetch["MongoDB에서 게시글 전부 가져오기"]
    Fetch --> Batch["BATCH_SIZE = 10개씩 묶기"]
    Batch --> Post

    subgraph IP["index_posts(배치)"]
        Post["배치의 게시글마다<br/>게시글 + 댓글"] --> Doc["make_document()<br/>제목 · 태그 · 본문 · 댓글"]
        Doc --> Len{"len(document) ≤ 1000?"}
        Len -- 예 --> One["청크 1개<br/>(document 그대로)"]
        Len -- 아니요 --> Split["CHUNKING<br/>문단별로 나누기"]
        Split --> Para{"문단 ≤ 1000?"}
        Para -- 예 --> P1["문단 = 청크"]
        Para -- 아니요 --> P2["문장 단위 300자로 묶기"]
        One & P1 & P2 --> Lists

        Lists["청크마다 리스트 4개에 추가<br/>ids: postId-number<br/>texts: title: … | text: chunk<br/>documents: chunk<br/>metadatas: postId · title · date"]
        Lists --> Embed["embed(texts)<br/>Gemini 임베딩"]
        Embed --> Del["이 배치 글의 예전 청크 삭제<br/>where post_id in 배치"]
        Del --> Add["collection.add()<br/>ids · embeddings · documents · metadatas"]
    end

    Add --> Col[("Chroma collection")]
    Add --> More{"남은 배치가 있나?"}
    More -- 예 --> Batch
    More -- 아니요 --> Clean

    subgraph CL["지워진 글 정리"]
        Clean["Chroma의 청크 전체 확인<br/>(id + metadata)"] --> Check{"metadata의 post_id가<br/>MongoDB에 있나?"}
        Check -- 없음 --> Remove["그 청크 id 삭제"]
    end

    Remove --> Col
    Check -- 있음 --> Keep["유지"]
```

- `embed()`는 글마다 부르지 않고, 배치의 청크를 모아 한 번 부릅니다.
- 청킹 기준은 [청킹 실험](chunking-experiment.md)으로 정했습니다.
- 코드: [`app/index.py`](../app/index.py), [`app/services/rag.py`](../app/services/rag.py)
