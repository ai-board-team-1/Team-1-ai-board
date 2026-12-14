# MCP detect_duplicate 5차 테스트 결과

## 1. 테스트 개요

-   기능: `detect_duplicate`
-   테스트 대상: MongoDB에 저장된 게시글과 입력 게시글의 중복 여부 비교
-   비교 방식:
    1.  원문 완전 일치 (`raw_exact`)
    2.  정규화 문자열 일치 (`normalized_exact`)
    3.  SHA-256 해시 비교 (`hash_match`)
    4.  문자열 유사도 (`SequenceMatcher`)
    5.  임베딩 유사도 (KURE-v3)

## 2. 테스트 1: 유사 게시글 비교

### 실행 결과

``` json
{
  "success": true,
  "is_duplicate": true,
  "count": 1,
  "thresholds": {
    "string_similarity": 0.75,
    "embedding_similarity": 0.85
  },
  "matches": [
    {
      "id": "6b1bd1cf6860c3fcc30f8579",
      "title": "Python 리스트와 튜플의 차이",
      "author": "student01",
      "raw_exact": false,
      "normalized_exact": false,
      "hash_match": false,
      "string_similarity": 0.9967,
      "embedding_similarity": 0.9359,
      "similarity": 0.9967
    }
  ]
}
```

### 결과 분석

  ---------------------------------------------------------------------------
  비교 항목                                        결과 판정 기준
  ------------------------ ---------------------------- ---------------------
  `raw_exact`                                   `false` 제목과 본문 원문이
                                                        모두 완전히 같아야 함

  `normalized_exact`                            `false` 정규화한 제목과
                                                        본문이 모두 같아야 함

  `hash_match`                                  `false` 정규화한 제목과
                                                        본문으로 계산한
                                                        SHA-256 해시가 같아야
                                                        함

  `string_similarity`                          `0.9967` 임계값 `0.75` 이상

  `embedding_similarity`                       `0.9359` 임계값 `0.85` 이상

  `is_duplicate`                                 `true` 비교 조건 중 하나
                                                        이상 충족
  ---------------------------------------------------------------------------

문자열 유사도는 제목 40%, 본문 60%의 가중치를 적용한 `SequenceMatcher`
결과다.

``` python
string_similarity = (title_score * 0.4) + (body_score * 0.6)
```

임베딩 유사도는 KURE-v3 벡터를 청크 단위로 비교한 코사인 유사도 결과다.

### 테스트 1 결론

완전 일치 비교 세 항목은 `false`였지만 문자열 유사도와 임베딩 유사도가
각각 설정 임계값을 넘어서 중복으로 판정됐다.

## 3. 테스트 2: 완전 일치 비교

### 테스트 데이터 조회

MongoDB에서 기존 게시글을 직접 조회했다.

``` bash
python -c 'import json; from bson import ObjectId; from database import posts_collection; p=posts_collection.find_one({"_id": ObjectId("6b1bd1cf6860c3fcc30f8579")}); print(json.dumps({"title": p["title"], "body": p["body"], "limit": 5}, ensure_ascii=False, indent=2))'
```

조회된 게시글:

``` json
{
  "title": "Python 리스트와 튜플의 차이",
  "body": "리스트는 요소를 추가하거나 수정할 수 있는 가변 자료형이고 튜플은 생성 후 요소를 변경할 수 없는 불변 자료형입니다. 두 자료형의 사용 목적과 차이를 알고 싶습니다.",
  "limit": 5
}
```

조회한 제목과 본문을 그대로 `detect_duplicate`에 입력해 테스트했다.

### 실행 결과

``` json
{
  "success": true,
  "is_duplicate": true,
  "count": 1,
  "thresholds": {
    "string_similarity": 0.75,
    "embedding_similarity": 0.85
  },
  "matches": [
    {
      "id": "6b1bd1cf6860c3fcc30f8579",
      "title": "Python 리스트와 튜플의 차이",
      "author": "student01",
      "raw_exact": true,
      "normalized_exact": true,
      "hash_match": true,
      "string_similarity": 1,
      "embedding_similarity": 0.9891,
      "similarity": 1
    }
  ]
}
```

### 결과 분석

  비교 항목                      결과 판정
  ------------------------ ---------- ---------------------
  `raw_exact`                  `true` 원문 완전 일치
  `normalized_exact`           `true` 정규화 후 완전 일치
  `hash_match`                 `true` SHA-256 해시 일치
  `string_similarity`           `1.0` 완전 일치
  `embedding_similarity`     `0.9891` 임계값 `0.85` 초과
  `is_duplicate`               `true` 중복 판정

### 테스트 2 결론

MongoDB에 저장된 원문을 그대로 입력한 결과, 세 가지 완전 일치 비교가
모두 `true`로 반환됐다.

문자열 유사도는 `1.0`, 임베딩 유사도는 `0.9891`로 계산됐다. 따라서 완전
일치 비교와 유사도 기반 비교가 모두 정상 작동하는 것을 확인했다.

## 4. 최종 검증 결과

  기능                     검증 결과
  ------------------------ -----------
  원문 완전 일치 비교      통과
  정규화 문자열 비교       통과
  SHA-256 해시 비교        통과
  SequenceMatcher 유사도   통과
  KURE-v3 임베딩 유사도    통과
  중복 여부 통합 판정      통과
  MCP Inspector 실행       통과

## 5. 최종 결론

`detect_duplicate`는 원문 완전 일치, 정규화 문자열 일치, SHA-256 해시
비교, 문자열 유사도, KURE-v3 임베딩 유사도를 이용해 게시글 중복 여부를
판정한다.

두 차례 테스트를 통해 다음을 확인했다.

-   유사 게시글은 완전 일치가 아니더라도 문자열 및 임베딩 유사도
    임계값을 넘으면 중복으로 판정된다.
-   동일한 원문을 입력하면 `raw_exact`, `normalized_exact`,
    `hash_match`가 모두 `true`로 반환된다.
-   완전 일치 테스트에서 문자열 유사도는 `1.0`, 임베딩 유사도는
    `0.9891`을 기록했다.
-   MCP Inspector에서 새 구현의 실행 및 결과 반환을 확인했다.

**최종 상태: 5가지 비교 방식과 통합 중복 판정 검증 완료.**
