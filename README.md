<img width="500px" src="docs/images/rag-evolution.png" />

# RAG 봇의 진화
RAG를 기반으로 동작한 AI 봇은 게시판의 데이터를 가지고 검색하는 기능만 있었다.

<img width="800px" src="https://velog.velcdn.com/images/iamodh/post/87c89d2a-f2f1-42e0-ac96-d373943231b5/image.png" />

RAG 봇을 에이전트로 진화시켜 더 다양한 기능을 제공하게 해 보았다.

# 에이전트

에이전트는 연결된 MCP 도구를 보고 사용자 질문에 대해 어떤 동작을 해야 할지 스스로 판단하고 응답한다.

에이전트는 Flask 서버 위에서 외부 AI 모델(Gemini) API를 호출하는 것이다.

<img width="800px" src="https://velog.velcdn.com/images/iamodh/post/cc9ce679-ed33-4198-91d5-d9514959b1f1/image.png"/>

1. Flask 서버가 MCP 클라이언트로 MCP 서버를 띄우고, Gemini는 MCP 도구 목록 중 어떤 도구를 사용해야 할지 선택한다.

2. MCP 서버가 도구 사용 결과를 응답하면, Gemini는 해당 응답을 다시 입력으로 가져와 사용자 요청을 처리할 수 있을지 판단한다.

3. MCP 도구 사용 결과가 실패하더라도 Gemini는 개발자가 지정한 최대 루프 횟수까지 다른 방법을 시도한다.

<img width="400px" src="https://velog.velcdn.com/images/iamodh/post/9af5dbef-f3e5-4780-bca0-944233952fb1/image.png"/>

에이전트도 기존 RAG 봇의 동작을 할 수 있게 RAG를 MCP API로 감싸 MCP 도구로 만들었다.

# 진화를 통해 얻은 것

## RAG 희소 검색어 이슈 해결

> 질문 : 크래프톤 정글 밥 어때? (top-k = 5)

<img width="700px" src="https://velog.velcdn.com/images/iamodh/post/ee1f7bef-fecd-42c0-b94f-9cba1158e392/image.png"/>

- 기존 RAG에서 query rewrite 또는 검색어 제외 방법을 고민했었음.
- 에이전트가 MCP 도구를 찾는 과정에서 자동으로 query rewrite를 수행함.

```
(.venv) (base) donghwan@donghwan-ui-MacBookPro w16-ai-board % .venv/bin/python app/ask_agent.py "크래프톤 정글 밥 어때?" 
2026-12-16 20:27:07,082 [board-mcp] HTTP Request: POST https://generativelanguage.googleapis.com/v1/models/gemini-embedding-2:batchEmbedContents "HTTP/1.1 200 OK"
2026-12-16 20:27:07,193 [board-mcp] semantic_search question=밥 어때 식단 맛 점심 저녁 밥플러스 found=5 (675ms)
[1] semantic_search {'question': '밥 어때 식단 맛 점심 저녁 밥플러스'} -> ok (679ms)
[끝] answered (4821ms, Gemini [1279, 1577]) 
[요청 유형] question
[사용한 도구] semantic_search
[답변] 식당은 점심, 저녁을 운영하고 아침은 운영하지 않습니다. 가격은 한 끼에 6,000원이며 10장을 사면 1장을 더 줍니다. 주말에는 점심만 운영하며, 식단은 매주 월요일 아침에 올라옵니다.
[출처] 캠퍼스 생활 안내서 (처음 온 사람용)
```

<img width="500px" src="https://velog.velcdn.com/images/iamodh/post/a10b0b58-25ed-42e5-9a23-48bdb40e31a6/image.png" />

> 사용자의 질문을 일부 보충하여 풍부한 답변을 얻을 수 있음

## MCP 도구 사용을 통해 다양한 기능 제공

- 글 상세 페이지에서 글 내용 요약하기
- 글 작성 페이지에서 제목, 내용, 또는 태그 추천 받기
- 입력 중이던 인풋 값을 가져와 응답한다.

<img width="500px" src="https://velog.velcdn.com/images/iamodh/post/d99b29c4-3d43-4d40-9ee7-6aa4a2f834e8/image.png" />

> 어떤 페이지의 상태라도 입력으로 받아 AI 모델을 호출할 수 있음

# 진화를 통해 잃은 것

## 토큰 사용량

도구를 쓰면 Gemini를 2번 이상 호출하므로 RAG보다 토큰 사용량이 많아진다.

## 응답 시간

| 질문 | RAG 중앙값 (범위) | 에이전트 중앙값 (범위) | 답변 |
|---|---|---|---|
| 코칭실 예약은 어떻게 해? | 5.2초 (2.2 ~ 5.8) | 5.8초 (5.3 ~ 6.3) | 둘 다 맞게 답함 |
| 크래프톤 정글 밥 어때? | 2.8초 (1.6 ~ 3.2) | 9.8초 (5.4 ~ 17.4) | RAG는 3번 모두 못 찾음, 에이전트는 3번 모두 식당 정보를 찾음 |
| 안녕 | 1.9초 (1.3 ~ 3.1) | 3.8초 (2.8 ~ 55.2) | 둘 다 인사함 |

# 해결 방법

## 토큰 사용량

```python3
def run_loop():

    # ...
    history += [step.model_dump(exclude_none=True) for step in reply.steps]

    # ...

    history.append({
        "type": "function_result",
        "call_id": call.id,
        "name": call.name,
        "result": text,
        "is_error": status != "ok",  # 실패한 이유도 Gemini가 읽고 다음 행동을 정합니다.
    })

    # ...

    return
```

1. 사용자가 에이전트에 질문 시 이전 대화 내용을 컨텍스트로 전달하지 않고, 한 에이전트 루프에서만 전달되는 history로 입력 컨텍스트 관리.

2. 단순 검색, 질문은 RAG 사용, MCP 도구 조합해야 하는 복잡한 기능에 에이전트 제공

## 응답 속도 줄이기

```python
# 도구를 쓴 뒤에는 이 모양의 JSON으로 답하게 합니다. 코드가 출처와 요청 유형을 꺼내 쓰기 위해서입니다.
ANSWER_FORMAT = {
    "type": "text",
    "mime_type": "application/json",
    "schema": {
        "type": "object",
        "properties": {
            "request_type": {"type": "string", "enum": ["question", "duplicate", "writing", "summary", "other"]},
            "answer": {"type": "string"},
            "source_ids": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["request_type", "answer", "source_ids"],
    },
}
```

1. 도구를 쓰면 Gemini는 한 질문에 두 번 이상 호출됨
2. Gemini 응답을 json으로 변환하여 코드에서 사용하기 위해 모든 호출에 형식화를 강제했음
3. 첫 호출에만 형식 강제를 제거하자 불필요한 검색과 Gemini 호출이 줄었음

도구 없이 바로 답하면 출처도 없으니 형식이 필요 없다. 도구를 쓰면 두 번째 호출부터 형식을 넣는다.

| | 고치기 전 | 고친 뒤 |
|---|---|---|
| 인사와 가벼운 말에 검색 | 5번 중 4번 | 7번 중 0번 |
| Gemini 호출 | 검색하면 2번 | 1번 |
| 전체 시간 | 2.2 ~ 6.8초 | 2.3 ~ 5.3초 |

## 적절한 MCP 도구 만들기

**이전**

```
(.venv) (base) donghwan@donghwan-ui-MacBookPro w16-ai-board % .venv/bin/python app/ask_agent.py "댓글이 가장 많은 글 뭐야?"  
2026-12-16 20:27:59,419 [board-mcp] search_posts keyword=None tags=[] start=None end=None found=10 (1ms)
2026-12-16 20:28:01,450 [board-mcp] get_post post_id=6b194c20a7e57259596b1b86 comments=2 (3ms)
2026-12-16 20:28:02,749 [board-mcp] get_post post_id=6b06ec38a7e57259596b1b85 comments=3 (2ms)
2026-12-16 20:28:04,301 [board-mcp] search_posts keyword=None tags=[] start=2026-11-01 end=None found=5 (1ms)
2026-12-16 20:28:05,570 [board-mcp] get_post post_id=6b154738a7e57259596b1b8e comments=2 (1ms)
[1] search_posts {'limit': 10} -> ok (5ms)
[2] get_post {'post_id': '6b194c20a7e57259596b1b86'} -> ok (7ms)
[3] get_post {'post_id': '6b06ec38a7e57259596b1b85'} -> ok (6ms)
[4] search_posts {'limit': 5, 'start_date': '2026-11-01'} -> ok (6ms)
[5] get_post {'post_id': '6b154738a7e57259596b1b8e'} -> ok (4ms)
[끝] max_steps (41565ms, Gemini [1284, 2015, 1279, 1532, 1250, 32791]) 
[요청 유형] question
[사용한 도구] search_posts, get_post
[답변] 댓글이 가장 많은 글은 MNIST 학습하는데 loss가 2.3에서 안 내려가요와 번아웃이 왔을 때 도움이 된 것, 그리고 나만무 주제는 어떻게 정하는 게 좋을까요? 글들입니다.
[출처] MNIST 학습하는데 loss가 2.3에서 안 내려가요, 번아웃이 왔을 때 도움이 된 것, 나만무 주제는 어떻게 정하는 게 좋을까요?
```

**이후**

```
(.venv) (base) donghwan@donghwan-ui-MacBookPro w16-ai-board % .venv/bin/python app/ask_agent.py "댓글이 가장 많은 글이 뭐야?"
2026-12-16 22:38:23,852 [board-mcp] most_commented_posts limit=5 found=5 (3ms)
[1] most_commented_posts {'limit': 5} -> ok (8ms)
[끝] answered (12803ms, Gemini [2088, 9509]) 
[요청 유형] question
[사용한 도구] most_commented_posts
[답변] 댓글이 가장 많은 글은 MNIST 학습하는데 loss가 2.3에서 안 내려가요, M 시리즈 맥에서 malloc-lab 빌드가 안 돼요, 비전공자인데 알고리즘 주차를 못 따라가겠어요, 맥북인데 모니터가 연결이 안 돼요로 각각 3개의 댓글이 달렸습니다.
[출처] MNIST 학습하는데 loss가 2.3에서 안 내려가요, M 시리즈 맥에서 malloc-lab 빌드가 안 돼요, 비전공자인데 알고리즘 주차를 못 따라가겠어요, 맥북인데 모니터가 연결이 안 돼요
```

> 사용자 요구 분석을 철저히 하여 MCP 도구 생성, instruction, parameter info, error message 구체적으로 작성

# 결론

1. **에이전트가 항상 RAG보다 나은 것은 아니다.** 단순 검색은 RAG가 빠르고, 검색어를 보충하거나 여러 도구를 조합해야 하는 요청은 에이전트가 잘 처리한다.

2. **에이전트는 구현 단계에서 최적화할 수 있다.** 첫 호출의 형식 강제를 빼서 불필요한 검색을 줄였고, 요구에 맞는 도구를 추가해 Gemini 호출을 6번에서 2번으로 줄였다. 코드뿐 아니라 AI 모델이 읽는 도구 설명과 instruction도 최적화 대상이다.

3. **이것은 추론 최적화와는 다르다.** 추론 최적화가 모델의 실행 자체를 빠르게 하는 것이라면, 여기서 한 일은 모델은 그대로 두고, 모델이 알맞은 도구를 바로 고르게 해서 호출 횟수를 줄인 것이다. 이 글에서는 이를 에이전트 최적화라고 부른다.

## 다음에 해볼 것

이번에는 에이전트 루프를 직접 구현했다. 같은 MCP 도구를 LangChain에 연결해, 프레임워크가 대신해 주는 것과 여전히 직접 해야 하는 것을 비교해 보고 싶다.

---

실행 방법, 폴더 구조, MCP 도구 목록은 [이전 README](docs/README-backup.md)에 있다.
