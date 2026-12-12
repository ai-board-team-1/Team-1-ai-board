

## 예외 처리 및 테스트 결과

### 1. 예외 처리 항목

| 예외 상황 | 처리 위치 | 처리 방법 | HTTP 상태 코드 |
|---|---|---|---|
| 잘못된 게시글 ID | Flask (`summarize_posts`) | `ObjectId()` 변환 실패 시 `InvalidId` 처리 | 400 |
| 존재하지 않는 게시글 | Flask (`summarize_posts`) | MongoDB 조회 결과가 `None`인지 확인 | 404 |
| Gemini API 호출 실패 | Flask (`summarize_posts`) | `try-except`로 예외 처리 (`except Exception`) | 500 |
| Gemini 요약 결과 없음 | Flask (`summarize_posts`) | `if not response.text`로 응답 텍스트 확인 | 500 |
| 서버 통신 실패 | JavaScript (`summarizePost`) | `fetch()` 실행 중 발생한 네트워크 오류를 `catch`로 처리 | HTTP 응답 없음 |

### 2. 테스트 결과

| 테스트 항목 | 테스트 방법 | 기대 결과 | 실제 결과 | 판정 |
|---|---|---|---|---|
| 잘못된 게시글 ID | 잘못된 형식의 ID로 API 요청 | 400 Bad Request | 400 반환 | 통과 |
| 존재하지 않는 게시글 | 유효한 ObjectId 형식이지만 존재하지 않는 ID로 요청 | 404 Not Found | 404 반환 | 통과 |
| Gemini API 호출 실패 | 테스트용 `raise Exception()`으로 강제 예외 발생 | 500 Internal Server Error 및 오류 메시지 출력 | 500 반환 및 오류 메시지 출력 | 통과 |
| Gemini 요약 결과 없음 | `if not response.text`를 임시로 `if True`로 변경 | 500 Internal Server Error 및 요약 결과 없음 메시지 출력 | 요약 결과 없음 메시지 출력 | 통과 |
| 서버 통신 실패 | Flask 서버 중단 후 브라우저에서 요약 버튼 클릭 | JavaScript `catch`에서 통신 오류 메시지 출력 | 통신 오류 안내 메시지 출력 | 통과 |

### 3. 테스트 후 복구 사항

- [x] 테스트용 `raise Exception()` 제거
- [x] `if True`를 `if not response.text`로 복구
- [x] 서버 통신 실패 테스트 완료 여부 확인

