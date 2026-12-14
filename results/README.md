# 실험 결과 정리 (시간 순)

이 폴더에는 임베딩 모델, 청크 크기, 실제 저장 실험 결과가 섞여 있습니다.
아래 순서대로 보면 어떤 데이터가 언제 늘었는지 알 수 있습니다.

## 1. 데이터 성장 순서

| 단계 | 게시글 | 댓글 | 합계 | 설명 |
|---|---:|---:|---:|---|
| 처음 시드 30개 | 30 | 33 | 63 | `seed-001`~`seed-030` |
| 따로 있던 테스트 글 3개 | 3 | 8 | 11 | 시드 키 없음. 평가에서는 제외 |
| 중복 데이터 9개 추가 | 9 | 9 | 18 | `seed-031`~`seed-039` |
| 청킹용 20개 추가 | 20 | 42 | 62 | `chunking-001`~`chunking-020` |
| 실제 게시판 합계 | 42 | 50 | 92 | 30 + 3 + 9 |
| 평가용 합계 | 59 | 84 | 143 | 실제 게시판 시드 81 + 청킹용 62 |

- 74개 = 처음 30개 시드(63) + 테스트 글 3개(11). 처음 길이 측정에 쓰인 수입니다.
- 92개 = 실제 게시판 전체(42/50). 시드 있는 81 + 시드 없는 11입니다.
- 143개 = 평가용입니다. 실제 게시판 시드 81 + 청킹용 62입니다.
- 62개 = 청킹용 20개 글의 기본 문서(20/42)입니다. 구조 단위 232개를 더하면 294행입니다.

## 2. 실험 순서

1. 임베딩 모델 길이/토큰 비교 (74개, 3개 모델)
   - 파일: `embedding_model_comparison/token_length_distribution.csv`
   - 결과: KURE 평균 53.86, Gemini 57.88 (74개 기준)

2. 실제 게시판 92개 측정 (KURE)
   - 파일: `embedding_model_comparison/embedding_measurements.csv`, `content_length_distribution.csv`, `model_summary.csv`
   - 결과: 92개 문서, KURE 2048차원. 이 파일에는 토큰 수가 없습니다.

3. 3개 모델 검색 평가 (143개, 질문 20개)
   - 파일: `embedding_evaluation/`
   - 최종 기준: `*_corrected.csv`. 원본은 수정 전입니다.
   - 결과: 세 모델 검색 성능은 거의 같습니다(Recall 0.9917, MRR 1.0, nDCG 1.0).

4. A/B/C 청크 크기 비교 (143개, KURE, 질문 20개)
   - 파일: `chunking_evaluation/`
   - 결과: 청크 195/163/149개입니다. 성능은 거의 같아서 B를 절충안으로 골랐습니다.

5. 청킹용 62개 토큰/구조 단위 측정 (KURE)
   - 파일: `chunking_token_measurement/`
   - 결과: 294행 = 기본 62 + 구조 단위 232입니다.

6. 실제 게시판 92개 저장
   - MongoDB `chunks` 컬렉션 92개입니다. 문서당 1청크입니다.

## 3. KURE를 선택한 이유

- 한국어 검색에 맞는 모델로 봤습니다. 이 프로젝트는 한국어 게시글과 댓글 검색이 목적입니다.
- 벡터가 2048차원으로 Gemini 3072차원보다 작습니다. 같은 수의 벡터를 저장하면 약 33% 공간이 적습니다.
- 74개 측정에서 평균 토큰이 53.86으로 Gemini 57.88보다 조금 적었습니다. 모델마다 토큰 기준이 달라서 비용/품질 우열은 단정하지 않습니다.
- 실행이 더 안정적이었습니다. Gemini 001은 429 오류가 있었고, Gemini 2는 문서마다 요청해서 요청 수가 많았습니다. KURE는 묶어서 보냈습니다.

중요: 검색 성능이 더 좋아서 고른 것은 아닙니다. 나중에 비교해보니 세 모델이 거의 같았습니다. 발표에서는 "실용적 기준으로 선택했고, 검색 성능은 동률"이라고 쓰세요.

## 4. 파일 표시와 정리

- `embedding_model_comparison/token_length_distribution.csv`: 74개 기준입니다. 그대로 두되 `(74개 기준)`이라고 표시하세요.
- `embedding_evaluation/model_comparison.csv`, `question_metrics.csv`: 수정 전 원본입니다. `(수정 전)`이라고 표시하세요.
- `embedding_evaluation/*_corrected.csv`: 최종 기준입니다.
- `embedding_evaluation/top5_search_results.csv`: 정답 라벨 10개가 틀렸습니다. 요약은 `_corrected`를 쓰고, 라벨은 나중에 재생성하세요.
- `chunking_evaluation/`: 최종입니다. `chunk_statistics.csv`는 `chunk_size_comparison.csv`와 같은 값이라 중복입니다.
- `chunking_token_measurement/`: 보조 측정입니다. 청킹용 62개만 포함합니다.
- `results/.DS_Store`: macOS 잡파일입니다. 무시하거나 삭제하세요.
- `scripts/measure_embedding_models.backup.py`: 백업이 아니라 3개 모델 측정 스크립트입니다. 이름 정리를 권합니다.

지우지 말고 옆에 표시만 하는 것을 권합니다. 나중에 "왜 이 숫자가 없지?"를 찾을 때 원본이 필요합니다.