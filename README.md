# jungle-ai-board

## 프로젝트 목표

작은 게시판 웹 애플리케이션을 만들고, 그 위에 AI 도우미 기능을 붙입니다.

게시판 자체는 복잡하지 않아도 됩니다. 중요한 것은 **게시글 데이터가 AI 검색, 도구 호출, 에이전트 판단에 어떻게 사용되는지** 이해하고 설명할 수 있는 것입니다.

## 기술 스택

| 구분 | 선택 |
| --- | --- |
| Frontend | HTML + CSS + JavaScript |
| API 호출 | fetch |
| Backend | Flask (Python) |
| Database | MongoDB (PyMongo) |
| AI API | Gemini API (답변 생성, 임베딩) |
| Vector Store | Chroma |
| 구조 | `app.py`(JSON API 입구)와 `services`(순수 로직) 분리 |

### 동작 방식 (CSR)

- 서버는 HTML을 만들지 않고 JSON API만 제공합니다.
- 브라우저의 JavaScript가 `fetch`로 API를 호출하고, 받은 JSON으로 게시판 목록, 보기, 쓰기 화면과 AI 질문창을 그립니다.

### 확장

- 도구 호출(Tool calling), MCP 서버, Agent가 모두 `services` 함수를 재사용합니다.
- 로직이 `services`에 모여 있어서, MCP와 Agent는 REST API를 거치지 않고도 같은 로직을 쓸 수 있습니다.

## 폴더 구조

```
app/
  app.py         # Flask 앱 진입점, JSON API 입구
  db.py          # MongoDB 연결
  seed.py        # 더미 게시글 추가 스크립트
  index.py       # 게시글을 Chroma에 저장하는 스크립트
  mcp_server.py  # 게시판 MCP 서버 (search_posts, semantic_search, get_post, summarize_thread, detect_duplicate, list_tags, most_commented_posts)
  ask_agent.py   # 터미널에서 에이전트를 시험하는 스크립트
  try_agent.py   # 도구를 한 번만 고르게 해 본 첫 실험 스크립트
  services/      # 순수 로직
    posts.py       # 게시글과 태그 조회, 조건 검색
    rag.py         # 임베딩, 의미 검색, 중복 글 찾기
    ai.py          # RAG 답변, 글 요약
    agent.py       # 에이전트 (도구 고르기와 실행 반복)
    mcp_client.py  # 에이전트가 MCP 서버에 연결하는 코드
    gemini.py      # Gemini 재시도 설정
  static/        # HTML, CSS, JS (화면)
```

## 왜 이렇게 정했나

- **HTML + CSS + JavaScript (CSR)**: 빌드 도구 없이 바로 시작할 수 있습니다. API가 처음부터 생겨서 화면, 도구 호출, MCP가 같은 API와 로직을 함께 쓸 수 있고, AI 답변처럼 화면 일부만 바뀌는 기능을 만들기 쉽습니다.
- **fetch**: 브라우저 내장 기능이라 별도 라이브러리가 필요 없습니다.
- **Flask**: 구조가 단순하고 코드량이 적어서 작은 게시판을 빠르게 만들고 AI 부분에 시간을 쓸 수 있습니다. Python이라 Gemini SDK와 Chroma를 바로 쓸 수 있습니다.
- **MongoDB**: 게시글을 JSON과 비슷한 문서로 그대로 저장하므로, API 응답이나 LLM에 넘길 데이터로 바꾸기 쉽습니다. 스키마를 미리 고정하지 않아도 돼서 필드를 추가하기 편합니다.
- **Gemini API**: 무료 등급이 있고, 텍스트 생성과 임베딩을 한 API로 해결할 수 있으며, 도구 호출을 지원합니다.
- **Chroma**: Python에서 설치만 하면 로컬에서 바로 쓸 수 있는 벡터 DB라, 게시글 임베딩을 저장하고 비슷한 글을 찾는 RAG 검색을 간단히 구현할 수 있습니다.

## 실행 방법

```bash
pip install -r requirements.txt
python app/seed.py   # 더미 게시글 추가 (MongoDB가 켜져 있어야 합니다)
python app/index.py  # 게시글을 임베딩해서 Chroma에 저장 (.env에 GEMINI_API_KEY가 있어야 합니다)
python app/app.py
```

브라우저에서 http://127.0.0.1:5001 을 열면 게시글 목록이 보입니다. 위쪽의 **실험실**에서 검색 결과와 Gemini가 참고한 청크를 확인할 수 있습니다.

글과 댓글을 쓰거나 고치거나 지우면 서버가 검색 색인도 바로 고칩니다. 서버를 켠 채 `index.py`를 따로 실행했을 때만 서버를 다시 시작하세요. 켜져 있던 서버는 다른 프로세스가 바꾼 색인을 바로 알지 못합니다.

## MCP 서버

Claude 같은 MCP 클라이언트가 게시판을 직접 찾아 읽을 수 있게 도구 7개를 내줍니다. 모든 도구가 게시판을 바꾸지 않습니다.

| 도구 | 하는 일 |
|---|---|
| `search_posts` | 키워드, 태그, 기간으로 글 찾기 (최신 글부터, 본문은 앞부분만) |
| `semantic_search` | 질문과 뜻이 가까운 글 찾기 (본문과 댓글 포함, 관련 글이 없어도 가까운 순서로 돌려줌) |
| `get_post` | 글 ID로 본문 전체와 댓글 읽기 |
| `summarize_thread` | 글과 댓글을 서버에서 Gemini로 요약해 요약, 핵심 정보, 풀리지 않은 질문 돌려주기 |
| `detect_duplicate` | 새로 쓰려는 글과 비슷한 기존 글 찾기 (임베딩 거리로 중복 판정) |
| `list_tags` | 게시판에서 쓰는 태그와 글 수를 많이 쓴 것부터 돌려주기 |
| `most_commented_posts` | 댓글이 많은 글부터 댓글 수와 함께 돌려주기 |

클라이언트가 서버를 하위 프로세스로 띄우고 stdin/stdout으로 주고받습니다(stdio). Flask 서버를 켜지 않아도 되지만 MongoDB는 켜져 있어야 합니다. 프로젝트 폴더에서 실행하세요.

```bash
# Claude Code에 등록하기
claude mcp add jungle-board -- .venv/bin/python app/mcp_server.py

# MCP Inspector로 도구를 하나씩 불러 보기 (Node.js 필요)
npx @modelcontextprotocol/inspector .venv/bin/python app/mcp_server.py
```

MCP 서버도 Flask 서버와 다른 프로세스입니다. MCP 서버를 켠 채 웹에서 글을 쓰면 `semantic_search`와 `detect_duplicate`가 그 글을 못 볼 수 있으니 MCP 서버를 다시 시작하세요.

## 에이전트

오른쪽 아래 채팅창에 물으면 에이전트가 답합니다. Gemini가 MCP 도구를 고르고, 코드가 실행한 결과를 보고 답하거나 다른 도구를 또 고릅니다.

```
질문 → Gemini가 판단 → 도구가 필요하면 MCP로 실행하고 결과를 붙여 다시 판단 (최대 5번)
                     → 필요 없으면 답변
```

채팅창은 화면에 따라 다른 정보를 함께 보냅니다.

| 화면 | 함께 보내는 것 | 할 수 있는 요청의 예 |
|---|---|---|
| 목록 | 없음 | "코칭실 예약은 어떻게 해?", "코칭실 예약 글 요약해줘" |
| 글 보기 | 보고 있는 글의 ID와 제목 | "이 글 요약해줘", "댓글 흐름을 정리해줘" |
| 글쓰기, 수정 | 쓰고 있는 제목, 본문, 태그 | "제목과 태그를 추천해줘", "새 글로 올려도 될까?", "빠진 내용이 있어?" |

답변 아래에 참고한 글과 사용한 도구가 나옵니다. 실행 과정은 MongoDB의 `agent_logs`에 남습니다.

터미널에서도 시험할 수 있습니다.

```bash
python app/ask_agent.py "코칭실 예약은 어떻게 해?"
python app/ask_agent.py "이 글 요약해줘" <글 ID>                        # 글 보기 화면처럼
python app/ask_agent.py "제목과 태그를 추천해줘" --content "본문"         # 글쓰기 화면처럼
```

### 한계

- 질문마다 새로 시작합니다. 이전 대화를 기억하지 않으므로 이어지는 질문도 온전한 문장으로 써야 합니다.
- 주간 리포트와 운영자 보조는 일부만 됩니다. 주제별로 글을 세는 도구와 게시판 전체의 댓글을 훑는 도구가 없습니다.
- 질문 하나에 Gemini를 여러 번 불러 RAG보다 느립니다. 무료 등급에서는 분당 15번, 하루 500번 한도에도 걸릴 수 있고(2026-12-16 기준), 이때는 잠시 후 다시 물어보라는 안내가 나옵니다.

### 관련 문서

- [에이전트 실행 흐름](docs/agent-draft-flow.html) (브라우저로 열기)
- [응답 시간 줄이기 실험](docs/agent-latency-experiment.md)
- [지시문은 언제 먹히고 언제 안 먹히나](docs/instruction-experiment.md)
