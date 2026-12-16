## 현재까지 구현한 API 목록
| Method | Endpoint                        | 기능                  | 구현 상태 |
| ------ | ------------------------------- | --------------------- | --------- |
| GET    | `/api/ai/hello`                 | Gemini 환영 인사 생성   | 구현 완료 |
| GET    | `/api/posts`                    | 게시글 목록 조회        | 구현 완료 |
| POST   | `/api/posts`                    | 게시글 작성             | 구현 완료 |
| GET    | `/api/posts/{post_id}`          | 게시글 상세 조회        | 구현 완료 |
| DELETE | `/api/posts/{post_id}`          | 게시글 삭제 (댓글·검색용 조각 함께 삭제) | 구현 완료 (2026-12-16, 로드맵 밖) |
| POST   | `/api/posts/{post_id}/comments` | 댓글 작성               | 구현 완료 |
| POST   | `/api/posts/{post_id}/summary`  | 게시글 및 댓글 요약     | 구현 완료 |
| POST   | `/api/rag/search`               | 질문으로 청크 top-k 검색 | 구현 완료 |
| POST   | `/api/rag/ask`                  | 게시판 데이터 기반 질문 답변 | 구현 완료(최소) |