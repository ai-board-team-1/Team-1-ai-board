# 발표: 코드와 Langfuse 노드로 보는 Agent · MCP · RAG

한 줄: **Agent는 `for` 반복문이고, MCP는 그 반복문이 LLM에게 건네는 메뉴판(`TOOL_SPECS`)이고, RAG는 메뉴 중 하나(`rag_search`)다.**
화면 두 개를 나란히 띄운다. 왼쪽은 `agent.py`의 `for` 문, 오른쪽은 같은 실행의 Langfuse trace.

시연 질문: "RAG에서 chunk size를 정하는 기준을 관련 글 원문까지 확인해서 자세히 알려줘"
(발표 전에 미리 실행해 trace를 탭에 열어두고, 캡처로 백업)

---

## 0. 먼저: 셋 다 라이브러리가 아니다 (용어를 섞지 않기)

| 단어 | 정체 | 라이브러리·프레임워크로 만들 수도 있지만 | 우리 코드 |
|---|---|---|---|
| **RAG** | **방법(기법)**: 검색한 근거를 프롬프트에 넣어 답하게 하는 방식 | LangChain, LlamaIndex 등 | `search.py` + `rag_search` / `/api/rag/ask` 직접 구현 |
| **MCP** | **규격(프로토콜)**: tool을 어떤 양식으로 공개하고 부를지 정한 약속 | `mcp` 파이썬 SDK = 이 규격을 구현한 라이브러리 | `TOOL_SPECS` 양식 + 외부 공개용 `mcp_server.py`(이것만 SDK 사용) |
| **Agent** | **구조(설계 방식)**: LLM이 결과를 보고 다음 행동을 고르는 반복 | LangGraph, OpenAI Agents SDK 등 | `agent.py`의 `for` 문 직접 구현 (같은 Agent를 LangGraph로 만든 `langgraph_agent.py`도 있음) |
| Gemini | **모델(LLM)** | `google-genai` = 이 모델을 부르는 SDK | `gemini_generate()` |
| Langfuse | **관측 도구** | — | `@observe()` |

말할 때 이렇게 구분한다:
- ✕ "MCP로 검색했다" → ○ "`rag_search` tool로 검색했다. 그 tool은 MCP 양식으로 정의돼 있다"
- ✕ "RAG 라이브러리를 썼다" → ○ "RAG 방식을 `search.py`로 직접 구현했다"
- ✕ "Agent를 깔았다 / Agent를 썼다" → ○ "Agent 루프를 `for` 문으로 직접 만들었다"
- ✕ "LangGraph가 Agent다" → ○ "LangGraph는 Agent를 만드는 프레임워크 중 하나다"

**포인트:** 같은 Agent를 `for` 문으로도, LangGraph로도 만들 수 있다. 그러니 Agent는 도구 이름이 아니라 **구조 이름**이다.

---

## 1. Agent = `for` 반복문 (agent.py `_run`, 275행 근처)

```python
for iteration in range(1, max_steps + 1):          # ← Agent 루프. 최대 5바퀴 (8단계 안전장치)

    # (A) MCP: tool 메뉴판을 LLM에게 건넨다
    declarations, tool_config = _config(allowed, force_tool=(iteration == 1))
    #   TOOL_SPECS의 이름·설명·입력 형식 → LLM이 읽는 tool 목록
    #   첫 바퀴는 mode="ANY" → tool을 최소 1번은 반드시 고르게 함 (8단계 "tool 1회 이상")

    # (B) LLM: 다음 행동을 "고르기만" 한다           → Langfuse 노드: gemini
    response = gemini_generate(
        contents=contents,
        config=types.GenerateContentConfig(
            tools=[types.Tool(function_declarations=declarations)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        ),                         # ↑ LLM이 tool을 직접 실행하지 못하게 끔. 실행은 우리 코드가 한다
    )
    calls = [p.function_call for p in parts if p.function_call]

    if not calls:                  # LLM이 "tool 더 안 불러도 된다" → 답변하고 종료
        answer = response.text
        break

    # (C) 오케스트레이터: LLM이 고른 tool을 "실제로 실행"   → Langfuse 노드: execute_tool_call
    for fc in calls:
        result, executed = execute_tool_call(fc.name, args, allowed, seen)
        if not result.get("success"):
            failures.append(...)   # 실패 이유 기록 → 최종 답변 끝에 표시 (8단계)
        reply_parts.append(types.Part.from_function_response(name=fc.name, response=result))

    contents.append(types.Content(role="user", parts=reply_parts))   # 결과를 대화에 붙이고 다음 바퀴
else:
    stopped_by = "max_steps"       # 5바퀴를 다 돌도록 끝나지 않으면 강제 종료 (8단계)
```

**포인트:** 반복문 **한 바퀴 = LLM이 한 번 고르고(B) → 코드가 실행(C)**.
"누가 고르나"는 (B), "누가 실행하고 막나"는 (C). 이 둘을 합친 게 Agent다.

---

## 2. Langfuse 노드 ↔ 코드 줄

```
agent_run                         ← run_agent()           @observe(name="agent_run")
├─ classify                       ← classify()             요청 유형 분류 (qa / writing / ...)
│   └─ gemini                         (규칙으로 안 정해지면 LLM에게 물음)
├─ gemini                         ← 1바퀴 (B)  "rag_search 불러줘"
├─ execute_tool_call              ← 1바퀴 (C)  rag_search 실행  → RAG
├─ gemini                         ← 2바퀴 (B)  결과 보고 "get_post 불러줘"
├─ execute_tool_call              ← 2바퀴 (C)  get_post 실행
└─ gemini                         ← 3바퀴 (B)  function_call 없음 → 최종 답변 → break
   (finalize)                     ← 답이 없을 때만: max_steps·오류로 끝났을 때 마무리
```

발표에서 짚을 것:
- `gemini` 노드를 열면 **입력에 tool 목록**(= MCP 양식)이, **출력에 function_call**(= "이거 불러줘")이 보인다. 실행 결과는 없다.
- `execute_tool_call` 노드를 열면 **실제 tool 결과**가 보인다. 실행은 여기서만 일어난다.
- `gemini`와 `execute_tool_call`이 **번갈아** 나오는 게 곧 `for` 문이 도는 모습이다. 노드 개수를 세면 몇 바퀴 돌았는지 보인다.
- trace metadata의 `run_id`로 MongoDB `agent_runs`·`/runs` 화면과 같은 실행을 찾을 수 있다.

---

## 3. MCP = 메뉴판(`TOOL_SPECS`) + 문지기(`call_tool`) (mcp_tools.py)

```python
TOOL_SPECS = {
    "rag_search": {
        "func": rag_search,
        "description": "질문과 의미가 비슷한 게시글을 임베딩으로 찾아 ... 게시판 내용에 대한 질문에 먼저 사용한다.",
        "parameters": {"type": "object",
                       "properties": {"question": {"type": "string"}, "limit": {"type": "integer"}},
                       "required": ["question"]},
    },
    ...  # search_posts, get_post, suggest_tags, detect_duplicate, summarize_thread
}
```
- LLM은 이 `description`과 `parameters`만 보고 고른다. (1장의 `_config`가 이걸 그대로 넘긴다)
- `call_tool(name, args)`이 실행 전에 **양식대로 들어왔는지** 검사한다: 없는 tool → `UNKNOWN_TOOL`, 모르는 입력·빠진 필수값 → 거절 (7단계)
- 실패도 **같은 형식** `{"success": False, "error_code": ..., "error": ...}`로 돌려준다 → LLM이 읽고 다음 바퀴에서 조정 (7단계)
- 같은 앱 안이라 MCP Client/Server 통신 없이 함수를 바로 부른다. `mcp_server.py`는 외부 앱(Claude Desktop 등)용 창구.

---

## 4. 오케스트레이터의 문지기 (agent.py `execute_tool_call`)

```python
def execute_tool_call(name, args, allowed, seen):
    if name not in allowed:      # 이 요청 유형에서 허용 안 된 tool → NOT_ALLOWED
        return {"success": False, "error_code": "NOT_ALLOWED", ...}, False
    if key in seen:              # 같은 tool + 같은 입력 재호출 → DUPLICATE_CALL (8단계)
        return {"success": False, "error_code": "DUPLICATE_CALL", ...}, False
    seen.add(key)
    return call_tool(name, args), True     # ← 여기서 MCP 문지기(call_tool)로 넘어감
```
**포인트:** LLM에게 "같은 거 또 부르지 마"라고 프롬프트로 부탁하는 것과 별개로, **코드가 막는다**.
LLM이 고집해도 실행이 안 된다.

---

## 5. RAG = 메뉴 중 하나, 그리고 단독 기능

**Agent 안에서:** `rag_search`는 tool 6개 중 하나. 검색만 하고 답변은 안 만든다. 답변은 Agent의 LLM이 만든다.
결과에 `insufficient: True`(최고 점수 < `RAG_MIN_SCORE`)가 붙으면 LLM이 다시 찾거나 "근거 부족"으로 답한다 (6단계).

**Agent 밖에서:** `/api/rag/ask` (app.py 276행)는 `for` 문이 **없다**.
```python
results = retrieve_chunks(question, k)                # 검색 (search.py — rag_search와 같은 엔진)
results, reranked = rerank_results(question, results) # 재정렬
if results[0]["score"] < MIN_RELEVANCE_SCORE:         # 근거 부족이면 LLM 안 부르고 끝
    return {"answer": "제공된 문서에서 근거를 찾지 못했습니다.", ...}
# 근거를 넣고 답변 생성 → 끝 (한 번)
```
**포인트:** 같은 검색 엔진을 쓰지만, 순서를 **코드가 정하면 RAG 기능**, **LLM이 고르면 Agent**.

---

## 6. 4분 흐름

| 시간 | 내용 | 화면 |
|---|---|---|
| 0:00–0:30 | "Agent, MCP, RAG 헷갈리죠? 셋 다 라이브러리가 아니라 구조·규격·방법이고, 코드로 보면 반복문·딕셔너리·함수예요" | 0장 표 + 층 그림 (`images/발표_층별_구분.png`) |
| 0:30–1:30 | `for` 문 한 바퀴 = (B) LLM이 고름 → (C) 코드가 실행. `automatic_function_calling=disable` 짚기 | 1장 코드 |
| 1:30–2:40 | Langfuse trace를 열고 `gemini` ↔ `execute_tool_call`이 번갈아 나오는 걸 코드 줄과 맞춰 보기. `gemini` 입력에 tool 목록(MCP), `execute_tool_call` 출력에 rag_search 결과(RAG) | 2장 + Langfuse |
| 2:40–3:30 | 틀리거나 부족하면? `insufficient`(RAG) · `success: False`(MCP 형식) · `DUPLICATE_CALL`·`max_steps`(오케스트레이터) | 3·4·5장 코드 / `images/발표_틀리면_누가.png` |
| 3:30–4:00 | 정리: 반복문(Agent)이 메뉴판(MCP)을 보여주고, 메뉴 중 하나가 검색(RAG). LLM은 고르기만, 실행과 막기는 코드 | — |
