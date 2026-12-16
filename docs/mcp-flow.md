# MCP 동작 흐름

게시판 MCP 서버(`app/mcp_server.py`)가 클라이언트와 어떻게 주고받는지 정리합니다. 실행과 등록 방법은 [이전 README](README-backup.md#mcp-서버)에 있습니다.

## 등장인물

**AI 모델과 클라이언트는 다른 존재입니다.** 둘을 나눠서 봐야 흐름이 보입니다.

| 누구 | 하는 일 | 하지 않는 일 |
|---|---|---|
| **AI 모델** (Claude 등) | 질문과 도구 설명을 보고 어떤 도구를 어떤 값으로 부를지 **결정** | MCP 서버와 직접 통신하지 않음. JSON-RPC를 모름 |
| **클라이언트** (Claude Code 등) | MCP 서버 실행, JSON-RPC 요청 보내기, 받은 도구 정보 보관, 모델과 서버 사이 **전달** | 어떤 도구를 부를지, 어떤 값을 넣을지 판단하지 않음 |
| **MCP 서버** (`mcp_server.py`) | 도구 목록 제공, 입력값 검증, 게시판 기능 실행, 결과를 응답으로 포장 | 먼저 말을 걸지 않음. 항상 요청에 응답만 함 |

엄밀히는 Claude Code 같은 앱 전체를 **호스트**, 그 안에서 서버 하나와 연결을 맡는 부분을 **클라이언트**라고 합니다. 모델 호출은 호스트가, JSON-RPC는 클라이언트가 합니다. 이 문서에서는 둘을 묶어 "클라이언트"라고 부릅니다.

## 흐름도

**모델은 결정하고, 클라이언트는 전달하고, 서버는 실행합니다.** 모델과 서버는 서로 직접 만나지 않고, 항상 클라이언트를 거칩니다.

```mermaid
flowchart TB
    subgraph Once["① 연결할 때 한 번 (모델 없음)"]
        direction LR
        C1["클라이언트"] -- "서버 실행 → initialize<br/>→ tools/list" --> S1["MCP 서버"]
        S1 -- "서버 정보 · 도구 설명서" --> C1
    end

    subgraph Every["② 질문할 때마다"]
        direction LR
        U(["사용자"]) --> C2["클라이언트<br/>(전달)"]
        C2 -- "질문 + 도구 설명서" --> M["AI 모델<br/>(결정)"]
        M -- "이 도구를 이 값으로" --> C2
        C2 -- "tools/call" --> S2["MCP 서버<br/>(검증 · 실행)"]
        S2 --> B[("게시판")]
        S2 -- "결과 또는 isError" --> C2
    end

    Once ~~~ Every
```

- **① 연결:** 클라이언트 앱이 켜질 때 스스로 합니다. 서버를 실행하고 인사(`initialize`)한 뒤, 도구 설명서(`tools/list`)를 받아 보관합니다. 모델은 아직 등장하지 않습니다.
- **② 질문:** 클라이언트가 질문과 보관해 둔 도구 설명서를 모델에게 넘깁니다. 모델이 "이 도구를 이 값으로 부르자"고 정하면, 클라이언트가 `tools/call`로 서버에 전달합니다. 결과(또는 `isError`)는 다시 클라이언트를 거쳐 모델에게 갑니다. 모델은 결과를 보고 답하거나, 값을 고쳐 다시 부릅니다.

stdio 방식 기준입니다. HTTP 방식에서는 두 가지만 달라집니다.

- **서버 실행 단계가 없습니다.** 서버를 미리 켜 두고, 클라이언트는 URL로 접속만 합니다.
- **통로가 다릅니다.** 요청은 stdin 대신 `POST /mcp`의 본문으로 가고, 응답은 stdout 대신 HTTP 응답 본문으로 옵니다.

## ① 연결: 클라이언트 ↔ MCP 서버

1. **클라이언트가 실행 명령으로 MCP 서버를 실행합니다.**
   `claude mcp add jungle-board -- .venv/bin/python app/mcp_server.py`는 서버를 실행하지 않고, "이 명령으로 띄운다"를 설정에 적어 둘 뿐입니다. 클라이언트가 켜질 때 이 명령을 운영체제에 요청해 서버를 **하위 프로세스**로 실행합니다. 그래서 서버는 내 권한으로 돌고, 클라이언트가 꺼지면 같이 꺼집니다.
2. **클라이언트가 `initialize` 요청을 보냅니다 (stdin).**
   서버는 실행된 뒤 아무것도 보내지 않고 stdin만 기다립니다. MCP에서는 항상 클라이언트가 먼저 요청합니다. 사용자나 모델이 보내는 게 아니라, 클라이언트 SDK가 연결하자마자 자동으로 보냅니다. 새 프로토콜에서는 `initialize` 대신 `discover`를 씁니다.
3. **서버가 응답합니다 (stdout).**
   서버 이름, 버전, 지원 기능(capabilities), `instructions`를 돌려줍니다.
   - `instructions`: 서버 전체에 대한 안내문입니다. 호스트가 보통 시스템 프롬프트에 넣지만, 무시하는 클라이언트도 있습니다.
   - 지원 기능: "tools를 제공한다" 같은 **목차**만 있고, 도구의 상세 정보는 없습니다.
4. **클라이언트가 `initialized` 알림을 보내고, 이어서 `tools/list`를 부릅니다.**
   응답 **한 번**에 모든 도구의 이름, docstring, 매개변수 설명, 제약, 기본값이 다 옵니다. 클라이언트는 이걸 보관해 두고, 모델에게 요청할 때마다 함께 넣어 줍니다. 그래서 모델이 매개변수 뜻을 물으러 서버를 오갈 필요가 없습니다. 대신 도구 설명이 매 요청의 토큰을 차지하므로 설명은 필요한 만큼만 짧게 씁니다.

`initialize`가 명함("저는 jungle-board이고 도구를 제공합니다")이라면, `tools/list`는 그 도구들의 사용 설명서입니다.

### stdio와 stdout, stderr

stdio는 사람이 입력을 치는 게 아니라, **프로세스의 기본 입출력 통로**로 주고받는 방식입니다.

```
클라이언트                                    MCP 서버 프로세스
   ── JSON-RPC 요청 한 줄 쓰기 ──▶  stdin  (0번) ──▶ 읽고 처리
   ◀── JSON-RPC 응답 한 줄 읽기 ──  stdout (1번) ◀── 응답 쓰기
   ◀── 로그 (화면 · 파일 · 버림) ──  stderr (2번) ◀── logging
```

- stdout과 stderr는 **물리적으로 다른 통로**입니다. 클라이언트가 내용을 보고 구분하는 게 아니라, 어느 통로로 왔는지로 구분합니다.
- 클라이언트는 stdout으로 온 모든 줄을 JSON-RPC로 해석합니다. 그래서 **서버에서 `print()`를 쓰면 안 됩니다.** JSON이 아닌 줄이 섞이면 해석에 실패하고, 클라이언트에 따라 그 줄을 버리거나 연결을 끊습니다. import한 라이브러리가 stdout에 출력해도 똑같이 깨집니다.
- 로그는 stderr에 씁니다. Python 표준 라이브러리 `logging`은 기본이 stderr입니다.
- stderr는 저장 공간이 아니라 흐르는 통로입니다. 쌓아 두고 나중에 보려면 `logging.FileHandler`로 파일에도 써야 합니다.

HTTP 방식에서는 클라이언트가 서버를 실행하지 않습니다. 우리가 서버를 먼저 켜 두고(`mcp.run(transport="streamable-http")`), 클라이언트는 URL로 접속합니다. JSON-RPC 내용은 같고 통로만 HTTP 요청과 응답으로 바뀝니다.

## ② 도구 호출: 모델이 정하고, 클라이언트가 전달합니다

- **파라미터를 만드는 건 AI 모델입니다.** "적절한 개수 가져와"라고 하면 모델이 `limit`의 설명과 범위(1~20, 기본값 10)를 보고 값을 고릅니다. 이유가 없으면 `limit`을 빼서 기본값이 쓰이기도 합니다.
- **클라이언트는 모델의 결정을 JSON-RPC `tools/call`로 바꿔 보낼 뿐**입니다. 값을 고치거나 판단하지 않습니다.
- 서버가 `isError: true`를 돌려주면 그 메시지가 모델에게 갑니다. 모델은 "고칠 방법"을 읽고 값을 고쳐 다시 부릅니다. 그래서 오류 메시지에는 무엇이 틀렸고 어떻게 고치면 되는지 적습니다.

## 오류 처리 흐름

도구 호출은 **문 두 개를 지나 실행**됩니다. 어디서 막히든 실패는 모델에게 "실패한 결과"로 돌아가고, 모델이 고칠 수 있는 실패에만 이유를 알려 줍니다.

```mermaid
flowchart LR
    Call(["tools/call"]) --> G1["문 1<br/>SDK 검증<br/>(타입 · 범위)"]
    G1 --> G2["문 2<br/>우리 검증<br/>(ToolError)"]
    G2 --> Run["실행<br/>(services)"]
    Run --> Ok(["성공 결과"])

    G1 -. 막힘 .-> Fix(["실패 + 이유<br/>모델이 고쳐서 재호출"])
    G2 -. 막힘 .-> Fix
    Run -. 예상 못 한 예외 .-> Hide(["실패, 이유는 숨김<br/>원인은 stderr 로그에"])
```

- **고칠 수 있는 실패** → 이유를 말해 줍니다. 모델이 값을 고쳐 다시 부릅니다.
- **고칠 수 없는 실패** → 이유를 숨기고 로그에만 남깁니다. 내부 정보를 지키기 위해서입니다.
- **둘 다 연결 오류가 아니라 `isError: true`인 결과**입니다. 연결이나 형식이 깨진 경우(프로토콜 오류)만 클라이언트 선에서 처리됩니다.

실제로 모델이 오류를 보고 다시 부른 기록은 [MCP 도구 실험](mcp-error-experiment.md)에 있습니다.

## 도구 정의 읽는 법: `search_posts`

```python
@mcp.tool(annotations=READ_ONLY)
def search_posts(
    keyword: Annotated[str | None, Field(description="제목이나 본문에 들어 있는 글자. 대소문자는 구분하지 않습니다.")] = None,
    ...
    limit: Annotated[int, Field(ge=1, le=posts.SEARCH_LIMIT, description="돌려받을 최대 글 개수")] = 10,
) -> dict:
    """키워드, 태그, 기간으로 게시글을 찾아 최신 글부터 돌려줍니다. ..."""
```

### `annotations=READ_ONLY`: 도구 전체의 성격

클라이언트에게 도구가 어떤 성격인지 알려 주는 힌트입니다. `tools/list` 응답에 도구마다 붙어서 갑니다.

| 힌트 | 뜻 |
|---|---|
| `readOnlyHint` | 아무것도 바꾸지 않고 읽기만 함 |
| `destructiveHint` | 지우거나 덮어쓰는 등 되돌리기 어려운 변경을 함 |
| `idempotentHint` | 같은 값으로 여러 번 불러도 결과가 같음 |
| `openWorldHint` | 외부 세계(인터넷, 외부 API 등)와 상호작용함 |

클라이언트는 이걸 보고 읽기 전용 도구는 바로 실행하고, 삭제 도구는 사용자에게 확인을 받는 식으로 정합니다. **힌트일 뿐 강제가 아닙니다.** 코드가 실제로 무엇을 하는지는 막아 주지 않습니다.

### `Annotated[타입, Field(...)]`: 매개변수 하나의 정보

`Annotated`는 Python 표준 `typing` 문법으로, 타입에 정보를 덧붙입니다. Python 자체는 덧붙인 정보를 무시하고, MCP SDK가 pydantic으로 읽어서 **입력 스키마를 만들고 입력값을 검증**합니다.

```
keyword: Annotated[str | None, Field(description="...")] = None
                   ─────────        ─────────────────      ────
                   타입 (강제)       설명 (안내)             기본값
```

| 부분 | 성격 | 어기면 |
|---|---|---|
| `str \| None`, `int` | **강제** | 숫자 자리에 글자를 보내면 SDK가 막고 오류를 돌려줌 |
| `ge=1, le=20` | **강제** | `limit: 99`는 함수가 실행되기 전에 막힘 |
| `description` | **안내** | 모델이 값을 정할 때 읽고 참고만 함. 어겨도 막지 않음 |
| `= None`, `= 10` | 기본값 | 값을 **아예 안 보냈을 때** 쓰임. 기본값이 있으면 선택 입력이 되고, 스키마의 `required`에서 빠짐 |

- 빈 문자열 `""`은 "안 보낸 것"이 아니라서 기본값이 쓰이지 않습니다. 그래서 도구 안에서 `keyword.strip() if keyword else None`으로 따로 처리합니다.
- 꼭 지켜야 하는 규칙은 `description`만으로는 부족합니다. 타입, `ge`/`le` 같은 제약, 또는 `ToolError`를 던지는 코드 검증으로 강제합니다.

### 모델이 보는 것과 못 보는 것

모델은 `tools/list`로 전달된 정보만 봅니다. 함수 코드는 보지 않습니다.

| 모델이 봄 | 모델이 못 봄 |
|---|---|
| 도구 이름 (함수 이름) | 함수 본문 (strip 처리, 날짜 비교, DB 조회) |
| 도구 설명 (docstring) | `log_call`, 반환값을 만드는 코드 |
| 매개변수 이름, 타입, `description`, 제약, 기본값 | `PREVIEW_LENGTH` 같은 상수 |
| `annotations` | |

그래서 "결과 본문은 앞부분만 있으니 전체는 `get_post`로 읽으세요"처럼 **모델이 알아야 하는 동작은 docstring이나 `description`에 적어야 합니다.**

## 로그

```python
logging.basicConfig(level=logging.INFO, format="%(asctime)s [board-mcp] %(message)s")
log = logging.getLogger("board-mcp")
```

- `logging`은 MCP SDK가 아니라 Python 표준 라이브러리입니다. `log`는 `Logger` 객체입니다.
- `basicConfig`는 프로그램 전체 설정이라서, MCP SDK와 Gemini SDK의 로그도 같은 모양으로 stderr에 나옵니다.
- 성공한 호출은 도구 끝의 `log_call()`이 이름, 입력값, 결과 개수, 걸린 시간을 남깁니다. 실패한 호출은 `log_call`까지 가지 않고, SDK가 `Tool '...' failed`로 남깁니다.

```
[board-mcp] get_post post_id=6a8e6970a7e57259596b1b75 comments=2 (1ms)
[board-mcp] Tool 'get_post' failed: "... post_id 'abc'는 형식이 틀렸습니다 ..."
```

MCP 프로토콜에도 서버가 `notifications/message`로 클라이언트에 로그를 보내는 기능이 있습니다. 이건 stdout 통로로 가는 정식 메시지라서 stderr 로그와 다르고, 지금 SDK에서는 deprecated로 표시돼 있습니다.
