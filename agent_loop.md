# Agent 루프란 (agent.py `_run()`의 for 루프 뜯어보기)

## 한 줄 요약

매 바퀴마다 `contents`(지금까지 주고받은 대화)에 tool 결과를 쌓아가면서,
LLM이 "더 필요해" 또는 "끝"이라고 할 때까지 **같은 질문을 반복해서 또 물어보는 것**이다.
`for iteration in range(1, max_steps + 1):` (최대 5번) 안에서 이 일이 일어난다.

## 예시: "이 글 제목 추천해줘" (writing 유형, 허용 tool: `suggest_tags`, `rag_search`)

| 반복 | LLM에게 보여주는 것 | LLM의 응답 | `calls` | 다음 동작 |
|---|---|---|---|---|
| 1번째 | 요청 + 쓸 수 있는 tool 목록 | "`suggest_tags` 불러줘" | 채워짐 | tool 실행 → 결과를 `contents`에 추가 → `answer` 아직 비어있음 → 루프 계속 |
| 2번째 | `suggest_tags` 결과까지 포함한 대화 | "`rag_search`도 불러줘" | 채워짐 | tool 실행 → 결과를 `contents`에 추가 → `answer` 아직 비어있음 → 루프 계속 |
| 3번째 | tool 결과 2개가 다 들어간 대화 | "이제 충분해, 최종 답변은 이거야" | **비어있음** | `if not calls: answer = ...; break` → 루프 끝 |

```mermaid
sequenceDiagram
    participant Orc as agent.py (_run 루프)
    participant LLM as Gemini (LLM)
    participant Tool as mcp_tools.py

    Note over Orc: iteration 1
    Orc->>LLM: 요청 + tool 목록 ["suggest_tags","rag_search"]
    LLM-->>Orc: function_call = suggest_tags(...)
    Orc->>Tool: suggest_tags 실행
    Tool-->>Orc: 결과
    Note over Orc: contents에 결과 추가, answer=None → 계속

    Note over Orc: iteration 2
    Orc->>LLM: (suggest_tags 결과 포함) 대화 + tool 목록
    LLM-->>Orc: function_call = rag_search(...)
    Orc->>Tool: rag_search 실행
    Tool-->>Orc: 결과
    Note over Orc: contents에 결과 추가, answer=None → 계속

    Note over Orc: iteration 3
    Orc->>LLM: (두 tool 결과 모두 포함) 대화
    LLM-->>Orc: function_call 없음, 텍스트 답변만
    Note over Orc: calls가 비어있음 → answer 채움 → break (루프 끝)
```

## 상태 관리 = 이 루프 동안 계속 누적되는 변수들

- `contents` — LLM과 주고받은 대화 전체 (다음 호출 때 통째로 다시 보냄)
- `seen` — 이미 부른 (tool, 입력) 쌍 → 중복 호출 방지
- `used` — 지금까지 실제로 쓴 tool 이름들
- `failures` — tool이 실패한 기록
- `steps` — 매 스텝 로그 (`/runs` 화면 타임라인이 이걸 그대로 보여줌)
- `answer` — LLM이 "더 필요 없다"고 하면 여기 최종 텍스트가 채워짐
- `stopped_by` — 왜 멈췄는지 (`answered`, `max_steps`, `llm_error`, ...)

## LangGraph는 무엇을 다르게 하는가

**루프가 하는 일 자체는 완전히 같다.** 다른 건 "그 일을 어떻게 코드로 적느냐"뿐이다.

지금 코드는 "질문하는 부분 / tool 실행하는 부분 / 끝내는 부분"이 전부 `_run()` 함수 하나의
for문 몸통 안에 if/break로 섞여 있다. LangGraph는 이 세 부분을 각각 별도의 작은 함수(노드)로
쪼개고, "질문한 다음 tool이 필요하면 → tool 함수로, 아니면 → 끝으로" 가는 화살표(조건부 엣지)를
**코드 구조로 선언**한다.

```mermaid
flowchart LR
    C[classify_node] --> S[setup_node]
    S --> L[llm_node]
    L -- "calls 있음 (tool 더 필요)" --> T[tool_node]
    T --> L
    L -- "calls 없음 (끝)" --> F[finalize_node]
    F --> END((END))
```

이 그림(노드/엣지)이 바로 `langgraph_agent.py`에서 `StateGraph`로 선언한 것과 같다.
코드를 안 읽어도 "질문 → tool → 질문 → tool → ... → 끝" 모양이 구조로 드러나는 것이
직접 구현(if/for가 섞인 한 함수)과의 차이다.
