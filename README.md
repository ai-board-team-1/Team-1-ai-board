# Team-1-ai-board
크래프톤 정글 1팀 AI 게시판 도우미 (RAG · MCP · Agent)

## 실행 방법

Docker와 Python 3.12가 필요하다. 명령은 Windows 기준이다. macOS와 Linux에서는 `venv/Scripts/python` 대신 `venv/bin/python`을 쓴다.

```bash
cp .env.example .env                   # OPENAI_API_KEY, GEMINI_API_KEY 값을 채운다
docker compose up -d                   # MongoDB (127.0.0.1:27017)
python -m venv venv                    # 처음 한 번
venv/Scripts/python -m pip install -r requirements.txt
venv/Scripts/python seed.py            # 게시글을 비우고 seed data를 다시 넣는다
venv/Scripts/python app.py             # http://127.0.0.1:5000
```

API 테스트는 `venv/Scripts/python -m pytest`로 돌린다.
