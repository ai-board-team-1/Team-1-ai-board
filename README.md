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
| 구조 | `routes`(JSON API 입구)와 `services`(순수 로직) 분리 |

### 동작 방식 (CSR)

- 서버는 HTML을 만들지 않고 JSON API만 제공합니다.
- 브라우저의 JavaScript가 `fetch`로 API를 호출하고, 받은 JSON으로 게시판 목록, 보기, 쓰기 화면과 AI 질문창을 그립니다.

### 확장

- 도구 호출(Tool calling), MCP 서버, Agent가 모두 `services` 함수를 재사용합니다.
- 로직이 `services`에 모여 있어서, MCP와 Agent는 REST API를 거치지 않고도 같은 로직을 쓸 수 있습니다.

## 폴더 구조

```
app/
  app.py         # Flask 앱 진입점
  db.py          # MongoDB 연결
  seed.py        # 더미 게시글 추가 스크립트
  index.py       # 게시글을 Chroma에 저장하는 스크립트
  mcp_server.py  # 게시판 MCP 서버 (search_posts, semantic_search, get_post, summarize_thread, detect_duplicate, list_tags)
  services/      # 순수 로직 (게시글 CRUD, 검색, AI 질문 등)
  routes/        # JSON API 입구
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

Claude 같은 MCP 클라이언트가 게시판을 직접 찾아 읽을 수 있게 도구 6개를 내줍니다. 모든 도구가 게시판을 바꾸지 않습니다.

| 도구 | 하는 일 |
|---|---|
| `search_posts` | 키워드, 태그, 기간으로 글 찾기 (최신 글부터, 본문은 앞부분만) |
| `semantic_search` | 질문과 뜻이 가까운 글 찾기 (본문과 댓글 포함, 관련 글이 없어도 가까운 순서로 돌려줌) |
| `get_post` | 글 ID로 본문 전체와 댓글 읽기 |
| `summarize_thread` | 글과 댓글을 서버에서 Gemini로 요약해 요약, 핵심 정보, 풀리지 않은 질문 돌려주기 |
| `detect_duplicate` | 새로 쓰려는 글과 비슷한 기존 글 찾기 (임베딩 거리로 중복 판정) |
| `list_tags` | 게시판에서 쓰는 태그와 글 수를 많이 쓴 것부터 돌려주기 |

클라이언트가 서버를 하위 프로세스로 띄우고 stdin/stdout으로 주고받습니다(stdio). Flask 서버를 켜지 않아도 되지만 MongoDB는 켜져 있어야 합니다. 프로젝트 폴더에서 실행하세요.

```bash
# Claude Code에 등록하기
claude mcp add jungle-board -- .venv/bin/python app/mcp_server.py

# MCP Inspector로 도구를 하나씩 불러 보기 (Node.js 필요)
npx @modelcontextprotocol/inspector .venv/bin/python app/mcp_server.py
```

MCP 서버도 Flask 서버와 다른 프로세스입니다. MCP 서버를 켠 채 웹에서 글을 쓰면 `semantic_search`와 `detect_duplicate`가 그 글을 못 볼 수 있으니 MCP 서버를 다시 시작하세요.
