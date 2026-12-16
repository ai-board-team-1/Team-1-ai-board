# AI 게시판 도우미

크래프톤 정글 개인 과제: Flask + Gemini로 게시판에 RAG, MCP, Agent 기능을 붙이는 프로젝트입니다.

## 전체 흐름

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
