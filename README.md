# AI 게시판 도우미

크래프톤 정글 개인 과제: Flask + Gemini로 게시판에 RAG, MCP, Agent 기능을 붙이는 프로젝트입니다.

## 전체 구조 한눈에

### 요청할 때마다 도는 흐름

왼쪽 화면에서 오른쪽 저장소로 요청이 흘러간다. 실선은 실제 호출, 점선은 같은 함수를 다른 곳에서 재사용한다는 뜻이다.

```mermaid
flowchart LR
    subgraph UI["① 화면 (브라우저)"]
        U1["게시판 목록·상세·글쓰기"]
        U2["AI 도우미 질문창"]
        U3["글쓰기 화면의<br/>'AI로 점검' 버튼"]
    end
    subgraph API["② Flask 라우트 (app.py)"]
        A1["/api/posts<br/>조회·작성·삭제·댓글"]
        A2["/api/rag/ask"]
        A3["/api/agent/run"]
        A4["/api/agent/check-draft"]
    end
    subgraph LOGIC["③ 처리 방식"]
        RAG["<b>RAG</b><br/>검색 → rerank → 점수 확인 → 답변<br/>코드가 정한 순서로 한 번"]
        AG["<b>Agent</b> · run_agent<br/>요청 분류 → tool 선택 반복<br/>LLM이 다음 행동을 고름 · 최대 5번"]
        CD["<b>AI로 점검</b> · check_draft<br/>중복 → 비슷한 글 → 상세 → 태그 → 판단<br/>코드가 정한 순서"]
    end
    LLM(["Gemini (LLM)"])
    subgraph TOOLS["④ tool (mcp_tools.py)"]
        T["search_posts · get_post · rag_search<br/>suggest_tags · detect_duplicate<br/>summarize_thread"]
        MS["mcp_server.py<br/>외부 MCP 클라이언트용 공개"]
    end
    DB[("⑤ MongoDB<br/>posts · chunks<br/>agent_runs · tool_logs")]

    U1 -->|글 조회·작성| A1
    U2 -->|질문| A2
    U2 -->|질문| A3
    U3 -->|제목·본문| A4
    A2 --> RAG
    A3 --> AG
    A4 --> CD
    RAG -->|근거 넣고 답변 요청| LLM
    AG <-->|"tool 목록 ↔ tool 선택·최종 답변"| LLM
    CD -->|중복·제목 판단| LLM
    AG -->|tool 호출| T
    CD -->|tool 호출| T
    T -.->|같은 함수| MS
    A1 -->|읽기·쓰기| DB
    RAG -->|벡터 검색| DB
    T -->|조회·검색| DB
    AG -->|실행 기록 저장| DB
    CD -->|실행 기록 저장| DB
```

### 끝난 뒤 들여다보는 흐름

Agent가 끝나면 기록이 MongoDB와 관측 도구에 남는다. 이쪽 도구들은 실행에 끼어들지 않고, 남은 기록을 읽기만 한다.

```mermaid
flowchart LR
    AG["Agent 실행<br/>(run_agent)"]
    LLM(["Gemini 호출"])
    DB[("MongoDB<br/>agent_runs · tool_logs")]
    subgraph AFTER["⑥ 끝난 뒤 들여다보기 — 실시간 흐름에 끼어들지 않음"]
        LF["Langfuse<br/>Agent 실행 trace"]
        PX["Phoenix<br/>LLM·임베딩 호출 trace"]
        RC["run_checks.py<br/>의심스러운 실행 골라내기"]
        AU["audit_runs.py<br/>터미널로 전체 훑기"]
        RU["/runs 화면<br/>하나씩 ⚠️ 표시"]
        RD["Raindrop<br/>조용한 실패 알림 (연동 예정)"]
    end
    AG -.->|trace| LF
    LLM -.->|trace| PX
    AG -.->|이벤트 전송 예정| RD
    AG -->|실행 기록 저장| DB
    DB -->|저장된 기록 읽기만| RC
    RC --> AU
    RC --> RU
```

### RAG와 Agent는 무엇이 다른가

| | RAG (`/api/rag/ask`) | Agent (`/api/agent/run`) |
|---|---|---|
| 다음 할 일을 누가 정하나 | 코드가 정해둔 순서 | LLM이 매번 고름 (어떤 tool을 부를지, 그만할지) |
| 흐름 | 검색 → rerank → 점수 확인 → 답변, 한 번 | 요청 분류 → [tool 선택 → 실행 → 결과 보고 다시 판단] 최대 5번 |
| 도구 | 검색 하나 | tool 6개 중 골라 씀. RAG 검색(`rag_search`)도 그중 하나 |
| 할 수 있는 일 | 질문에 근거 있는 답 | 질문 답변, 중복 확인, 글쓰기 보조, 댓글 요약 |
| 필요한 안전장치 | 점수가 기준 미만이면 답하지 않음 | 최대 반복 횟수, 같은 호출 반복 차단, 실패 기록 |

한 줄로: **RAG는 정해진 길을 한 번 가고, Agent는 RAG를 도구로 들고 다니며 어떤 길로 갈지 LLM이 고른다.**
"AI로 점검"은 Agent와 같은 tool을 쓰지만 순서는 코드가 정한다.

## Agent 루프 상세

지금 실제로 돌아가는 흐름 (agent.py, 별도 MCP client/server 왕복 없음)

같은 프로세스 안에서 `agent.py`가 `mcp_tools.py` 함수를 바로 호출한다. "MCP"는 tool을 표준 규격으로
정의해 둔 것일 뿐, 이 루프 안에서는 client/server 통신이 없다.

```mermaid
sequenceDiagram
    participant User as 사용자(브라우저)
    participant Flask as Flask (app.py)
    participant Orc as agent.py (오케스트레이터)
    participant LLM as Gemini (LLM)
    participant Tool as mcp_tools.py (tool 함수)
    participant DB as MongoDB

    User->>Flask: POST /api/agent/run
    Flask->>Orc: run_agent(request_text)
    Orc->>LLM: classify() 로 요청 유형 분류
    LLM-->>Orc: intent (qa / writing / ...)

    loop 최대 MAX_STEPS(5)회
        Orc->>LLM: 지금까지 대화 + 호출 가능한 tool 목록
        LLM-->>Orc: tool 호출 요청 "또는" 최종 답변
        alt tool을 요청함
            Orc->>Tool: execute_tool_call(name, args)
            Tool->>DB: 검색/조회 (rag_search 등)
            DB-->>Tool: 결과
            Tool-->>Orc: result (성공/실패 + 근거)
            Orc->>LLM: tool 결과를 다시 전달 (다음 판단 요청)
        else tool 필요 없음 (판단 종료)
            Note over Orc,LLM: LLM이 "더 안 불러도 됨"을 응답으로 표현
        end
    end

    Orc->>DB: agent_runs / tool_logs 저장
    Orc-->>Flask: 답변 + 사용한 tool + 근거
    Flask-->>User: JSON 응답
```
