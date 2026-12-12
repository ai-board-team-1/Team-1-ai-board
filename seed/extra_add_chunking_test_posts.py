"""
청킹 실험용 게시글 및 댓글 추가 스크립트
실행 위치:
    ai-board 프로젝트 루트
실행:
    python seed/extra_add_chunking_test_posts.py
특징:
    - 기존 seed 데이터 수정하지 않음
    - dataset_type으로 실험 데이터 구분
    - _seed_key로 중복 삽입 방지
    - 게시글과 댓글을 별도 임베딩 문서로 활용 가능
    - 구조 기반 청킹 및 재귀적 청킹 검증용 데이터
"""
from datetime import datetime, timedelta, timezone
from database import posts_collection
def make_post(
    seed_key,
    title,
    body,
    author,
    tags,
    comments,
    days_ago,
):
    """게시글 데이터 생성"""
    created_at = (
        datetime.now(timezone.utc)
        - timedelta(days=days_ago)
    )
    formatted_comments = []
    for index, comment in enumerate(comments):
        formatted_comments.append({
            "author": comment["author"],
            "body": comment["body"],
            "created_at": created_at + timedelta(
                minutes=(index + 1) * 7
            ),
        })
    return {
        "_seed_key": seed_key,
        "dataset_type": "chunking_test",
        "title": title,
        "body": body.strip(),
        "author": author,
        "tags": tags,
        "comments": formatted_comments,
        "created_at": created_at,
    }
CHUNKING_TEST_POSTS = [
    # ==================================================
    # 1. 개념 정리
    # ==================================================
    make_post(
        "chunking-001",
        "Python의 얕은 복사와 깊은 복사 정리",
        """
## 얕은 복사란?

얕은 복사(shallow copy)는 새로운 최상위 객체를 만들지만 내부에 있는 중첩 객체까지 새로 복사하지는 않는다. 따라서 원본과 복사본이 내부 객체를 함께 참조할 수 있다.

```python
original = [[1, 2], [3, 4]]
copied = original.copy()

copied[0][0] = 100
print(original)
```

최상위 리스트는 서로 다르지만 첫 번째 내부 리스트는 같은 객체이기 때문에 원본에도 변경이 반영된다.

## 깊은 복사란?

깊은 복사(deep copy)는 내부에 포함된 객체까지 재귀적으로 복사한다.

```python
import copy

original = [[1, 2], [3, 4]]
copied = copy.deepcopy(original)

copied[0][0] = 100
print(original)
```

중첩된 리스트나 딕셔너리를 독립적으로 수정해야 할 때 사용할 수 있다.

## 선택 기준

얕은 복사는 내부 객체를 공유해도 되는 경우에 적합하다. 깊은 복사는 중첩 객체의 변경이 원본에 영향을 주지 않아야 하는 경우에 적합하다.

깊은 복사는 복사해야 하는 객체가 많을수록 비용이 커질 수 있으므로 무조건 깊은 복사를 사용하는 것은 바람직하지 않다.
        """,
        "dev_a",
        ["Python", "복사", "자료구조"],
        [
            {
                "author": "dev_b",
                "body": "얕은 복사에서 최상위 객체와 내부 객체의 참조가 어떻게 다른지 이해했습니다."
            },
            {
                "author": "dev_c",
                "body": "딕셔너리 안에 리스트가 있는 경우에도 같은 원리가 적용되나요?"
            },
        ],
        20,
    ),

    make_post(
        "chunking-002",
        "HTTP 요청에서 GET과 POST를 구분하는 기준",
        """
## GET 요청

GET은 서버에 저장된 리소스를 조회할 때 사용하는 HTTP 메서드다. 일반적으로 요청 데이터는 URL의 query string에 포함된다.

```http
GET /api/posts?page=2&limit=10 HTTP/1.1
Host: example.com
```

GET 요청은 동일한 요청을 반복해도 서버의 상태를 변경하지 않는 안전한 메서드로 설계되어 있다.

## POST 요청

POST는 서버에 데이터를 제출해 새로운 리소스를 생성하거나 서버 측 처리를 요청할 때 사용한다.

```http
POST /api/posts HTTP/1.1
Content-Type: application/json

{
  "title": "HTTP 메서드 정리",
  "body": "GET과 POST의 차이"
}
```

요청 본문에 데이터를 담을 수 있지만 POST라고 해서 자동으로 데이터가 암호화되는 것은 아니다. 전송 구간의 보호는 HTTPS가 담당한다.

## API 설계 시 고려 사항

조회 기능은 GET, 새로운 게시글 생성은 POST로 구분하는 것이 일반적이다.

메서드의 의미를 일관되게 사용하면 API를 호출하는 클라이언트가 요청의 목적을 예측하기 쉽다.

GET 요청에 상태 변경 로직을 넣지 않아야 브라우저나 프록시의 캐시, 크롤러 등의 동작으로 예기치 않은 변경이 발생하는 일을 줄일 수 있다.
        """,
        "dev_b",
        ["Backend", "HTTP", "API"],
        [
            {
                "author": "dev_d",
                "body": "POST 본문도 HTTPS를 사용하지 않으면 네트워크에서 노출될 수 있다는 뜻이죠?"
            },
            {
                "author": "dev_a",
                "body": "네. HTTP 메서드와 암호화는 별개의 개념이고 전송 구간 암호화는 HTTPS가 담당합니다."
            },
        ],
        19,
    ),

    make_post(
        "chunking-003",
        "이진 탐색의 동작 원리와 경계 조건",
        """
## 이진 탐색의 전제 조건

이진 탐색(binary search)은 정렬된 배열에서 특정 값을 찾는 알고리즘이다. 탐색 범위의 중간 원소와 목표 값을 비교해 절반의 범위를 제거한다.

## 반복문 구현

```python
def binary_search(values, target):
    left = 0
    right = len(values) - 1

    while left <= right:
        mid = (left + right) // 2

        if values[mid] == target:
            return mid

        if values[mid] < target:
            left = mid + 1
        else:
            right = mid - 1

    return -1
```

`left`와 `right`는 현재 탐색 구간의 양 끝 인덱스다.

`left <= right` 조건은 탐색 구간에 원소가 하나만 남은 경우도 검사하기 위해 필요하다.

## 경계 조건 확인

빈 배열에서는 처음부터 left가 right보다 크므로 반복문에 진입하지 않는다.

목표 값이 배열의 첫 원소나 마지막 원소인 경우도 정상적으로 처리해야 한다.

목표 값이 존재하지 않으면 탐색 범위가 좁아지다가 반복문이 종료되고 -1을 반환한다.

## 시간 복잡도

매 반복마다 탐색 범위가 절반으로 줄어들기 때문에 시간 복잡도는 O(log N)이다.

단, 정렬되지 않은 배열에 이진 탐색을 적용하면 올바른 결과를 보장할 수 없다.
        """,
        "dev_c",
        ["Algorithm", "Python", "이진탐색"],
        [
            {
                "author": "dev_e",
                "body": "right를 len(values)로 두는 구현과 len(values)-1로 두는 구현은 조건도 달라져야 하나요?"
            },
            {
                "author": "dev_c",
                "body": "네. 반열린 구간 [left, right)을 쓰면 right=len(values), 반복 조건은 left < right로 설계하는 방식이 일반적입니다."
            },
        ],
        18,
    ),

    make_post(
        "chunking-004",
        "데이터베이스 인덱스가 조회 속도에 미치는 영향",
        """
## 인덱스의 목적

데이터베이스 인덱스는 특정 컬럼의 값을 기준으로 데이터를 빠르게 찾기 위한 자료구조다.

인덱스가 없으면 조건에 맞는 행을 찾기 위해 테이블의 많은 행을 순차적으로 확인할 수 있다.

## 인덱스가 있는 경우

B-tree 계열 인덱스는 정렬된 탐색 구조를 이용해 검색 범위를 줄인다.

```sql
CREATE INDEX idx_users_email ON users(email);

SELECT id, email
FROM users
WHERE email = 'user@example.com';
```

## 인덱스의 비용

인덱스는 조회 성능을 개선할 수 있지만 저장 공간을 추가로 사용한다.

INSERT, UPDATE, DELETE가 발생하면 관련 인덱스도 함께 갱신해야 하므로 쓰기 작업의 비용이 증가할 수 있다.

모든 컬럼에 인덱스를 생성하는 방식은 적절하지 않다.

실제 쿼리의 WHERE, JOIN, ORDER BY 조건과 데이터 분포를 확인하고 실행 계획을 기준으로 판단해야 한다.

## 복합 인덱스

여러 컬럼으로 구성된 복합 인덱스는 컬럼의 순서가 중요하다.

`(status, created_at)` 인덱스는 status 조건을 먼저 사용하는 쿼리에서 유리할 수 있다.

하지만 created_at만 단독으로 조건에 사용하는 쿼리까지 항상 효율적으로 처리한다고 볼 수는 없다.

인덱스 생성 전후의 실행 계획과 실제 응답 시간을 함께 비교하는 것이 좋다.
        """,
        "dev_d",
        ["Database", "SQL", "Index"],
        [
            {
                "author": "dev_b",
                "body": "인덱스를 만들면 조회는 빨라질 수 있지만 쓰기 비용과 저장 공간이 증가하는군요."
            },
            {
                "author": "dev_g",
                "body": "복합 인덱스에서 컬럼 순서를 정할 때 실제 조회 조건의 빈도도 고려해야겠네요."
            },
        ],
        17,
    ),

    # ==================================================
    # 2. 알고리즘 및 코드 분석
    # ==================================================

    make_post(
        "chunking-005",
        "Python 예외 처리와 사용자 응답 설계",
        """
## 예외 처리의 역할

예외 처리는 실행 중 발생한 오류를 감지하고 적절한 후속 동작을 수행하기 위한 기능이다.

모든 예외를 무조건 잡는 것이 아니라 예상 가능한 실패 상황을 구분하는 것이 중요하다.

## 구체적인 예외 처리

```python
try:
    post_id = int(request.args.get("post_id"))
except (TypeError, ValueError):
    return {"error": "post_id는 정수여야 합니다."}, 400
```

입력값을 정수로 변환하는 과정에서 발생할 수 있는 예외만 처리했다.

이처럼 처리하려는 실패 원인과 예외 유형을 맞추면 다른 프로그래밍 오류를 숨길 가능성이 줄어든다.

## 외부 서비스 호출

외부 API를 호출할 때는 연결 실패, 시간 초과, 인증 실패, 서버 오류 등을 구분할 필요가 있다.

사용자에게는 서비스 내부의 스택 트레이스를 그대로 노출하지 않고 요청을 다시 시도할 수 있는지 또는 입력을 수정해야 하는지 판단할 수 있는 메시지를 제공한다.

```python
try:
    response = requests.post(
        api_url,
        json=payload,
        timeout=10
    )
    response.raise_for_status()

except requests.Timeout:
    return {"error": "외부 서비스 응답 시간이 초과되었습니다."}, 504

except requests.HTTPError:
    return {"error": "외부 서비스가 요청을 처리하지 못했습니다."}, 502

except requests.RequestException:
    return {"error": "외부 서비스에 연결하지 못했습니다."}, 502
```

## 로그와 사용자 메시지의 분리

로그에는 원인 분석에 필요한 예외 정보와 요청 식별자를 기록할 수 있다.

사용자 응답에는 내부 경로나 비밀 키, 상세 스택 트레이스를 포함하지 않는다.

같은 오류를 로그와 사용자 메시지에서 서로 다른 수준으로 표현하는 것이 핵심이다.
        """,
        "dev_e",
        ["Python", "Backend", "Exception"],
        [
            {
                "author": "dev_a",
                "body": "HTTPError와 RequestException의 처리 순서도 중요하겠네요. 상위 예외가 먼저 잡히면 세부 분류가 안 될 수 있겠습니다."
            },
            {
                "author": "dev_e",
                "body": "맞습니다. 구체적인 예외부터 처리하고 공통 상위 예외를 마지막에 처리해야 합니다."
            },
        ],
        16,
    ),

    make_post(
        "chunking-006",
        "RAG 검색에서 문서 청킹이 필요한 이유",
        """
## 문서 전체를 한 번에 임베딩하는 문제

게시글 하나를 긴 문자열로 합쳐 임베딩하면 문서의 여러 주제가 하나의 벡터에 섞일 수 있다.

사용자의 질문이 게시글의 특정 문단이나 코드 설명에 관한 것이라면 전체 문서 벡터만으로는 관련 구간을 정확하게 찾기 어려울 수 있다.

## 청크 단위 검색

문서를 의미 있는 구간으로 나누고 각 구간을 독립적으로 임베딩하면 검색 결과가 질문과 관련된 부분을 더 구체적으로 가리킬 수 있다.

검색 결과에는 원본 게시글 ID와 청크 순서 등의 메타데이터를 함께 저장할 수 있다.

## 구조 기반 청킹

문서에 제목, 소제목, 문단, 목록, 코드 블록이 있다면 먼저 문서 구조를 기준으로 나눈다.

문단의 의미를 유지하고 코드 블록이 설명과 분리되지 않도록 하는 것이 중요하다.

## 재귀적 청킹

구조를 기준으로 나눈 구간 중 목표 토큰 수를 초과하는 구간은 다시 작은 단위로 나눈다.

예를 들어 긴 소제목 아래에 여러 문단이 있다면 문단 경계부터 활용한다.

하나의 문단 자체가 너무 길면 문장이나 더 작은 텍스트 단위로 분할한다.

## 청킹 결과 검증

분할 결과에서 원문 누락이나 중복이 발생하지 않는지 확인해야 한다.

또한 청크별 토큰 수, 청크 개수, 문서별 청크 분포를 측정해야 한다.

목표 크기와 overlap은 임의로 고정하기보다 실제 데이터 분포와 검색 평가 결과를 바탕으로 결정하는 편이 타당하다.
        """,
        "dev_f",
        ["RAG", "Embedding", "Chunking"],
        [
            {
                "author": "dev_c",
                "body": "구조 기반 분할을 먼저 하고 긴 구간에만 재귀 분할을 적용한다는 순서가 핵심이네요."
            },
            {
                "author": "dev_g",
                "body": "청크에 제목이나 상위 소제목 정보를 함께 넣을지도 검색 실험에서 비교하면 좋겠습니다."
            },
        ],
        15,
    ),

    make_post(
        "chunking-007",
        "Flask 게시글 API의 요청 흐름 기록",
        """
## API 요청 흐름

게시글 목록 API는 클라이언트의 GET 요청을 받아 데이터베이스에서 게시글을 조회하고 JSON 형태로 반환한다.

라우트 함수는 요청을 해석하고 서비스 로직을 호출하며, 데이터베이스 접근과 응답 변환을 적절히 분리하는 것이 유지보수에 유리하다.

```python
@app.get("/api/posts")
def get_posts():
    page = request.args.get(
        "page",
        default=1,
        type=int
    )

    limit = request.args.get(
        "limit",
        default=10,
        type=int
    )

    if page < 1 or limit < 1 or limit > 100:
        return {"error": "잘못된 페이지 요청입니다."}, 400

    skip = (page - 1) * limit

    posts = list(
        posts_collection.find({})
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )

    return jsonify([
        serialize_post(post)
        for post in posts
    ])
```

## 페이지네이션 계산

페이지 번호가 1부터 시작한다면 첫 페이지의 skip은 0이다.

페이지 크기가 10일 때 두 번째 페이지는 앞의 10개를 건너뛰므로 skip은 10이 된다.

`(page - 1) * limit` 식으로 계산할 수 있다.

## 직렬화가 필요한 이유

MongoDB 문서의 `_id`는 ObjectId 타입일 수 있다.

JSON은 ObjectId를 기본 타입으로 표현하지 못하므로 API 응답에 사용하기 전에 문자열로 변환해야 한다.

datetime 값도 ISO 8601 문자열 등 JSON에서 표현할 수 있는 형태로 바꾸는 과정이 필요하다.

## 개선할 부분

현재 예시는 빈 필터로 전체 게시글을 조회한다.

실제 서비스에서는 공개 여부, 검색 조건, 사용자 권한 등을 필터에 반영해야 한다.

또한 skip 기반 페이지네이션은 뒤쪽 페이지로 갈수록 비용이 커질 수 있으므로 데이터 규모가 커지면 cursor 기반 방식도 검토할 수 있다.
        """,
        "dev_g",
        ["Flask", "MongoDB", "API"],
        [
            {
                "author": "dev_d",
                "body": "serialize_post에서 ObjectId와 datetime을 변환하는 책임을 분리하면 라우트 코드가 더 단순해지겠네요."
            },
            {
                "author": "dev_b",
                "body": "limit 상한을 둔 것도 한 번의 요청으로 너무 많은 데이터를 반환하지 않게 하기 위한 거죠?"
            },
        ],
        14,
    ),

    make_post(
        "chunking-008",
        "트랜스포머의 Self-Attention 계산 과정",
        """
## 입력 표현

Self-Attention은 입력 토큰들이 서로의 정보를 참고해 새로운 표현을 만드는 연산이다.

입력 행렬 X에 학습 가능한 가중치 행렬을 곱해 Query, Key, Value를 만든다.

```python
Q = X @ W_q
K = X @ W_k
V = X @ W_v
```

Q는 현재 위치가 어떤 정보를 찾는지, K는 각 위치가 어떤 정보를 제공할 수 있는지 비교하는 데 사용된다.

V는 attention 가중치에 따라 실제로 합산되는 정보다.

## Attention score

Query와 Key의 내적을 계산하면 각 토큰 쌍의 유사도 점수를 얻는다.

차원이 커질 때 내적의 크기가 지나치게 커지는 현상을 완화하기 위해 Key 차원의 제곱근으로 나눈다.

```python
scores = Q @ K.transpose(-2, -1) / math.sqrt(d_k)
weights = softmax(scores, dim=-1)
output = weights @ V
```

## 마스크 적용

언어 모델이 다음 토큰을 예측하는 경우 현재 위치보다 미래에 있는 토큰을 참조하면 안 된다.

Causal mask는 미래 위치의 score를 softmax 이전에 매우 작은 값으로 바꿔 해당 위치의 attention 가중치가 사실상 0이 되도록 한다.

## Multi-Head Attention

여러 attention head는 서로 다른 투영 공간에서 정보를 계산한다.

각 head의 출력을 이어 붙인 뒤 출력 투영 행렬을 적용한다.

head 수를 늘리는 것만으로 성능이 보장되는 것은 아니며 모델 차원과 학습 조건을 함께 고려해야 한다.
        """,
        "dev_h",
        ["AI", "Transformer", "Attention"],
        [
            {
                "author": "dev_a",
                "body": "softmax 전에 mask를 적용하는 이유가 궁금했는데 미래 위치의 확률이 0에 가까워지도록 하는 것이군요."
            },
            {
                "author": "dev_h",
                "body": "네. softmax 이후에 단순히 값을 0으로 바꾸면 확률 합이 1이 아니게 되므로 보통 score 단계에서 마스킹합니다."
            },
        ],
        13,
    ),

    # ==================================================
    # 3. CS 및 개발 학습 기록
    # ==================================================

    make_post(
        "chunking-009",
        "프로젝트에서 환경 변수와 비밀 정보 관리하기",
        """
## 환경 변수의 역할

환경 변수는 실행 환경에 따라 달라지는 설정값을 코드와 분리하는 방법이다.

데이터베이스 접속 URI, 외부 API 키, 디버그 모드 등을 소스 코드에 직접 작성하지 않고 실행 환경에서 주입할 수 있다.

## 로컬 개발 환경

`.env` 파일을 사용하면 로컬에서 필요한 값을 관리하기 편하다.

```env
MONGODB_URI=mongodb+srv://...
GEMINI_API_KEY=...
```

Python에서는 python-dotenv의 load_dotenv()로 파일의 값을 환경 변수에 로드할 수 있다.

```python
import os
from dotenv import load_dotenv

load_dotenv()

mongo_uri = os.getenv("MONGODB_URI")

if not mongo_uri:
    raise RuntimeError(
        "MONGODB_URI 환경 변수가 설정되지 않았습니다."
    )
```

## 저장소에 포함하지 않기

`.env` 파일은 Git에 커밋하지 않아야 한다.

`.gitignore`에 파일명을 추가하고, 이미 원격 저장소에 비밀 정보가 올라갔다면 파일에서 지우는 것만으로 충분하지 않다.

노출된 키를 폐기하거나 재발급해야 한다.

## 배포 환경

배포 환경에서는 플랫폼이 제공하는 Secret 또는 Environment Variables 설정 기능을 이용할 수 있다.

개발 환경과 운영 환경의 설정을 분리하고 로그에 비밀 값이 출력되지 않도록 주의해야 한다.

## 설정 오류 진단

환경 변수가 비어 있는지 확인할 때 실제 비밀 값을 출력하지 않는다.

변수의 존재 여부나 길이, 설정된 환경 이름 정도만 확인하는 방식이 안전하다.
        """,
        "dev_i",
        ["Python", "DevOps", "Security"],
        [
            {
                "author": "dev_e",
                "body": ".env를 gitignore에 추가하는 것과 이미 커밋된 키를 재발급하는 것은 별개의 조치라는 점을 기억해야겠네요."
            },
            {
                "author": "dev_i",
                "body": "맞습니다. Git 기록에 남아 있을 수 있으므로 노출된 자격 증명은 유출된 것으로 간주해야 합니다."
            },
        ],
        12,
    ),

    make_post(
        "chunking-010",
        "MongoDB 게시글과 댓글을 저장하는 데이터 모델",
        """
## 게시글 문서 구조

게시글과 댓글을 함께 조회하는 경우 댓글 수가 많지 않다면 댓글을 게시글 문서 내부 배열에 포함하는 임베디드 모델을 사용할 수 있다.

```python
post = {
    "title": "MongoDB 데이터 모델",
    "body": "게시글 본문",
    "author": "developer",
    "comments": [
        {
            "author": "reviewer",
            "body": "댓글 내용",
            "created_at": datetime.now(timezone.utc),
        }
    ],
    "created_at": datetime.now(timezone.utc),
}
```

## 임베디드 모델의 장점

게시글을 조회할 때 댓글도 함께 가져올 수 있어 조회 흐름이 단순하다.

게시글과 댓글이 함께 생성되고 함께 조회되는 패턴이라면 자연스러운 구조다.

## 분리 컬렉션을 고려할 상황

댓글이 매우 많아지거나 댓글만 독립적으로 페이지네이션하고 수정하는 요구가 커지면 별도 컬렉션을 고려할 수 있다.

이 경우 댓글 문서에 게시글 ID를 저장하고 필요한 시점에 별도 조회하거나 aggregation으로 결합할 수 있다.

## 데이터 모델 결정 기준

데이터 모델은 관계형 데이터베이스의 정규화 규칙만으로 결정하지 않는다.

실제 조회 패턴, 문서 크기 제한, 갱신 빈도, 동시성, 페이지네이션 요구를 함께 살펴야 한다.

현재 프로젝트의 seed 데이터처럼 게시글마다 소수의 댓글을 함께 저장하고 상세 화면에서 함께 조회한다면 임베디드 댓글 구조가 구현을 단순하게 만들 수 있다.
        """,
        "dev_j",
        ["MongoDB", "Database", "Backend"],
        [
            {
                "author": "dev_c",
                "body": "댓글을 항상 별도 컬렉션으로 만들어야 하는 것은 아니군요."
            },
            {
                "author": "dev_j",
                "body": "네. 조회 패턴과 데이터 증가량에 따라 임베디드와 참조 모델을 선택하면 됩니다."
            },
        ],
        11,
    ),

    make_post(
        "chunking-011",
        "긴 기술 문서를 검색용 데이터로 변환한 과정",
        """
## 원본 데이터 확인

검색용 데이터를 만들기 전에 원본 게시글의 필드와 자료형을 확인했다.

제목, 본문, 태그, 작성자, 작성일, 댓글은 역할이 다르므로 하나의 문자열로 무작정 합치지 않고 필드별로 관리하기로 했다.

## 임베딩 입력 구성

게시글 본문을 임베딩할 때 제목과 태그를 함께 포함하면 본문만으로는 드러나지 않는 주제를 보완할 수 있다.

다만 검색 결과를 화면에 표시할 때 사용할 원본 제목, 작성자, 날짜 등의 메타데이터는 별도로 보존한다.

예를 들어 임베딩 입력은 다음처럼 구성할 수 있다.

```text
제목: MongoDB 인덱스 설계
태그: Database, MongoDB
본문:
인덱스는 조회 조건에 맞는 데이터를 빠르게 찾기 위한 자료구조다.
...
```

## 댓글 처리

댓글은 게시글 본문과 다른 사용자의 질문이나 보충 설명을 담을 수 있다.

댓글을 게시글 본문에 단순 연결하면 검색 결과에서 질문의 출처를 구분하기 어려워진다.

따라서 댓글은 별도의 임베딩 문서로 만들고 원본 게시글 ID를 메타데이터로 연결하는 방식을 검토했다.

## 긴 문서 처리

긴 본문은 먼저 제목, 소제목, 문단, 목록, 코드 블록 등 문서 구조를 기준으로 분할한다.

구조 단위 하나가 목표 토큰 수를 넘으면 그 구간에 한해 더 작은 단위로 재귀적으로 나눈다.

짧은 제목이나 댓글까지 일괄적으로 같은 크기로 자르는 방식은 피한다.

## 검증 항목

변환 이후에는 원본과 청크의 연결 관계, 텍스트 누락, 중복, 토큰 수 분포를 확인해야 한다.

게시글 단위 통계와 댓글 단위 통계를 분리하면 어떤 유형에서 긴 청크가 발생하는지 파악하기 쉽다.
        """,
        "dev_k",
        ["RAG", "Data Pipeline", "Embedding"],
        [
            {
                "author": "dev_f",
                "body": "댓글을 별도 문서로 만들되 post_id를 연결하는 방식이면 검색 후 원 게시글로 이동하기도 쉽겠네요."
            },
            {
                "author": "dev_k",
                "body": "네. 댓글 자체의 작성자와 작성일도 메타데이터로 유지할 계획입니다."
            },
        ],
        10,
    ),

    make_post(
        "chunking-012",
        "모델 학습 데이터의 Train과 Validation 분리",
        """
## 데이터 분리 목적

Train 데이터는 모델 파라미터를 학습하는 데 사용하고 Validation 데이터는 학습 중 모델의 일반화 성능과 설정을 비교하는 데 사용한다.

Validation 데이터를 학습에 직접 사용하면 평가 결과가 낙관적으로 보일 수 있다.

## 무작위 분리

```python
from sklearn.model_selection import train_test_split

train_data, val_data = train_test_split(
    dataset,
    test_size=0.2,
    random_state=42,
    shuffle=True,
)
```

random_state를 고정하면 같은 입력 데이터와 라이브러리 조건에서 분리 결과를 재현하기 쉽다.

## 데이터 누수 주의

같은 사용자의 유사한 기록이 Train과 Validation에 동시에 포함되면 모델이 실제보다 좋은 성능을 보일 수 있다.

시간 순서가 중요한 예측 문제에서는 과거 데이터를 Train, 이후 데이터를 Validation으로 나누는 것이 더 적절할 수 있다.

## 전처리 순서

정규화, 결측값 대체, 특성 선택처럼 데이터에서 통계량을 학습하는 전처리는 Train 데이터로만 fit해야 한다.

Validation에는 Train에서 학습한 변환을 적용한다.

```python
scaler.fit(train_features)

train_scaled = scaler.transform(train_features)
val_scaled = scaler.transform(val_features)
```

전체 데이터에 먼저 fit한 뒤 나누면 Validation의 정보가 학습 과정에 유입되는 데이터 누수가 발생한다.

## 평가 결과 해석

Validation 점수 하나만으로 모델을 결정하지 말고 데이터 분할 방식, 클래스 비율, 평가 지표, 반복 실험의 변동성을 함께 확인해야 한다.
        """,
        "dev_l",
        ["Machine Learning", "Evaluation", "Data"],
        [
            {
                "author": "dev_h",
                "body": "스케일러를 전체 데이터에 fit한 다음 분리하면 안 된다는 점이 중요하네요."
            },
            {
                "author": "dev_l",
                "body": "네. Train에서 계산한 평균과 표준편차를 Validation에 그대로 적용해야 합니다."
            },
        ],
        9,
    ),

    # ==================================================
    # 4. 프로젝트 구현 기록
    # ==================================================

    make_post(
        "chunking-013",
        "비동기 함수와 await의 실행 흐름",
        """
## async 함수

Python에서 async def로 정의한 함수는 coroutine function이다.

호출하면 함수 본문이 즉시 일반 함수처럼 끝까지 실행되는 것이 아니라 coroutine 객체를 반환한다.

## await의 역할

await는 awaitable 객체의 결과를 기다리는 표현식이다.

기다리는 동안 이벤트 루프는 실행 가능한 다른 작업을 진행할 수 있다.

```python
import asyncio

async def fetch_data():
    await asyncio.sleep(1)
    return {"status": "ok"}

async def main():
    result = await fetch_data()
    print(result)

asyncio.run(main())
```

## 동시 실행

여러 비동기 작업을 순차적으로 await하면 각 작업이 끝난 뒤 다음 작업을 시작한다.

asyncio.gather()를 사용하면 여러 coroutine을 함께 실행하도록 예약할 수 있다.

```python
async def main():
    results = await asyncio.gather(
        fetch_data(),
        fetch_data(),
        fetch_data(),
    )
    print(results)
```

## 주의할 점

비동기 함수 안에서 시간이 오래 걸리는 동기 함수를 실행하면 이벤트 루프가 막힐 수 있다.

비동기 네트워크 라이브러리를 사용하거나 CPU 작업을 별도 프로세스 또는 스레드로 분리하는 방식을 고려해야 한다.

async를 붙였다는 이유만으로 함수가 자동으로 병렬 실행되는 것은 아니다.

실제 동시성은 coroutine을 어떻게 예약하고 기다리는지에 따라 달라진다.
        """,
        "dev_m",
        ["Python", "Async", "Backend"],
        [
            {
                "author": "dev_i",
                "body": "async 함수 호출만 하고 await하지 않으면 실행 결과를 받지 못하는 거군요."
            },
            {
                "author": "dev_m",
                "body": "맞습니다. coroutine 객체를 생성한 상태로 남을 수 있으므로 실행 환경에 맞게 await하거나 task로 등록해야 합니다."
            },
        ],
        8,
    ),

    make_post(
        "chunking-014",
        "서비스 로그에서 요청 단위 추적 정보를 남기는 방법",
        """
## 로그의 목적

로그는 서비스에서 발생한 이벤트와 오류를 사후 분석하기 위한 기록이다.

단순히 오류 메시지만 남기면 여러 사용자의 요청이 동시에 처리될 때 어떤 로그가 같은 요청에 속하는지 구분하기 어렵다.

## 요청 ID

요청이 들어올 때 고유한 request_id를 만들거나 전달받아 로그에 포함할 수 있다.

프록시나 API Gateway가 이미 요청 ID를 제공한다면 신뢰할 수 있는 형식인지 검증한 뒤 사용할 수 있다.

```python
import uuid
from flask import g, request

@app.before_request
def assign_request_id():
    g.request_id = (
        request.headers.get("X-Request-ID")
        or str(uuid.uuid4())
    )

@app.after_request
def add_request_id(response):
    response.headers["X-Request-ID"] = g.request_id
    return response
```

## 구조화 로그

문자열 하나에 모든 정보를 붙이는 대신 JSON 필드로 기록하면 로그 시스템에서 요청 경로, 상태 코드, 처리 시간, request_id 등을 기준으로 검색하기 쉽다.

## 민감 정보 제외

Authorization 헤더, 비밀번호, API 키, 개인정보가 로그에 그대로 기록되지 않도록 해야 한다.

오류 분석에 필요한 값과 저장해서는 안 되는 값을 구분해야 한다.

## 장애 분석 흐름

요청 ID로 관련 로그를 모은 다음 오류가 발생한 단계, 외부 서비스 응답, 데이터베이스 작업 여부를 확인한다.

사용자에게 반환한 오류 코드와 내부 로그의 예외 유형을 함께 비교하면 원인을 좁힐 수 있다.
        """,
        "dev_n",
        ["Logging", "Backend", "Monitoring"],
        [
            {
                "author": "dev_d",
                "body": "요청 ID를 응답 헤더에도 넣으면 사용자 문의가 들어왔을 때 추적하기 편하겠습니다."
            },
            {
                "author": "dev_n",
                "body": "네. 다만 클라이언트가 임의로 보낸 값을 그대로 신뢰하지 않도록 검증이 필요합니다."
            },
        ],
        7,
    ),

    make_post(
        "chunking-015",
        "임베딩 모델 비교 실험의 평가 기준",
        """
## 실험 목적

임베딩 모델 비교는 벡터 차원이나 처리 속도만으로 결론을 내리기 어렵다.

실제 서비스에서 해결하려는 검색 질문에 대해 관련 문서를 얼마나 상위에 가져오는지 확인해야 한다.

## 평가 데이터 구성

평가 질문은 게시글의 제목만 보고 쉽게 답할 수 있는 질문에 치우치지 않도록 구성한다.

본문에만 답이 있는 질문, 댓글의 보충 설명이 필요한 질문, 비슷한 주제를 구분해야 하는 질문을 포함한다.

## 검색 지표

Recall@K는 관련 문서 중 상위 K개 결과에 포함된 비율을 측정한다.

MRR은 첫 번째 관련 결과가 나타나는 순위를 기준으로 평가한다.

nDCG는 관련성 등급과 검색 순위를 함께 반영한다.

## 실험 조건 통제

모델 간 비교에서는 동일한 원본 데이터, 동일한 청킹 결과, 동일한 평가 질문, 동일한 검색 설정을 사용해야 한다.

모델마다 입력 길이 제한이 다르면 잘림 여부와 토큰 수를 함께 기록한다.

## 결과 해석

검색 지표가 높더라도 임베딩 생성 비용이나 응답 지연이 서비스 요구사항을 넘으면 채택하기 어렵다.

반대로 차원이 작고 빠른 모델이라도 한국어 질문에서 관련 문서를 놓친다면 검색 품질 측면에서 적합하지 않을 수 있다.

## 다음 실험

먼저 평가 질문별 정답 문서와 관련성 기준을 확정한다.

이후 모델별 검색 결과를 저장하고 실패 사례를 분석해 청킹 문제인지 임베딩 모델 문제인지 구분한다.
        """,
        "dev_o",
        ["Embedding", "RAG", "Evaluation"],
        [
            {
                "author": "dev_k",
                "body": "모델 비교 시 청킹 결과까지 동시에 바꾸면 어떤 요소가 성능에 영향을 줬는지 알기 어렵겠네요."
            },
            {
                "author": "dev_o",
                "body": "맞습니다. 우선 청킹을 고정하고 모델을 비교한 뒤 별도 실험에서 청킹 전략을 바꾸는 편이 해석하기 쉽습니다."
            },
            {
                "author": "dev_f",
                "body": "실패 사례를 질문 유형별로 분류하면 한국어 형태소나 긴 문맥 처리에서 발생하는 문제도 확인할 수 있겠습니다."
            },
        ],
        6,
    ),

    # ==================================================
    # 5. AI / RAG 실험 기록
    # ==================================================

    make_post(
        "chunking-016",
        "긴 본문과 코드 블록을 함께 다루는 청킹 설계",
        """
## 문서 구조를 먼저 보존하기

개발 게시글은 설명 문단과 코드 블록이 번갈아 등장하는 경우가 많다.

단순히 글자 수 기준으로 자르면 코드의 시작과 끝이 분리되거나 코드가 설명과 떨어질 수 있다.

## 구조 기반 분할 단계

먼저 제목과 소제목을 파악하고 각 소제목 아래의 문단, 목록, 인용문, 코드 블록을 구조 단위로 추출한다.

이때 상위 제목과 소제목의 경로를 각 구간의 메타데이터로 보존하면 검색 결과의 문맥을 복원하기 쉽다.

예를 들어 다음 문서는 세 개의 구조 단위로 나눌 수 있다.

```markdown
## 원인
요청 값이 문자열로 전달되는데 정수라고 가정했다.

## 수정 코드
```python
page = request.args.get("page", default=1, type=int)
```

## 확인 결과
잘못된 입력은 400 응답으로 처리한다.
```

## 긴 구조 단위의 재귀적 분할

소제목 아래에 긴 설명이 있거나 코드 블록이 목표 토큰 수를 크게 초과하면 해당 구조 단위만 재귀적으로 분할한다.

우선 문단 경계를 확인하고 문단 내부가 여전히 길면 문장 경계를 활용한다.

코드라면 함수나 클래스, 논리적으로 독립된 블록을 우선 고려한다.

## 분할 시 주의할 점

코드 블록을 무조건 줄 단위로 나누면 함수의 선언부와 본문이 분리될 수 있다.

설명 문단도 문장 중간에서 끊으면 지시 대상이나 원인과 결과가 분리될 수 있다.

따라서 토큰 수 제한뿐 아니라 의미 단위 보존 여부를 함께 확인해야 한다.

## 검증

최종 청크를 원래 순서대로 결합했을 때 원문이 복원되는지, 코드 펜스와 문단이 누락되지 않았는지 확인한다.

청크마다 원본 게시글 ID, 구조 경로, 순서 번호를 저장하면 추적이 가능하다.
        """,
        "dev_p",
        ["RAG", "Chunking", "Code"],
        [
            {
                "author": "dev_g",
                "body": "코드 블록은 함수 단위로 나누는 것이 줄 수 기준보다 의미를 잘 보존할 수 있겠네요."
            },
            {
                "author": "dev_p",
                "body": "네. 다만 함수 하나가 너무 길면 내부 논리 블록을 기준으로 추가 분할하는 예외가 필요합니다."
            },
        ],
        5,
    ),

    make_post(
        "chunking-017",
        "API 응답 상태 코드와 오류 계약 정리",
        """
## 성공 응답

API는 요청이 정상적으로 처리되었는지 상태 코드로 표현한다.

조회 성공은 일반적으로 200, 리소스 생성 성공은 201을 사용할 수 있다.

## 클라이언트 오류

잘못된 입력은 400, 인증 정보가 없거나 유효하지 않은 경우는 401, 접근 권한이 없는 경우는 403, 리소스를 찾지 못한 경우는 404로 표현할 수 있다.

## 서버 및 외부 의존성 오류

서버 내부의 예상하지 못한 오류는 500으로 표현한다.

외부 서비스의 응답을 정상적으로 처리할 수 없는 경우에는 상황에 따라 502, 응답 시간 초과에는 504를 고려할 수 있다.

## 일관된 오류 응답

```json
{
  "error": {
    "code": "POST_NOT_FOUND",
    "message": "게시글을 찾을 수 없습니다."
  }
}
```

오류 응답에는 클라이언트가 처리할 수 있는 안정적인 오류 코드와 사용자에게 표시할 메시지를 분리해 두는 것이 좋다.

내부 예외 메시지를 그대로 반환하면 구현 세부 사항이나 민감한 정보가 노출될 수 있다.

## API 계약 관리

상태 코드와 응답 본문 형식을 엔드포인트마다 다르게 만들면 클라이언트의 오류 처리가 복잡해진다.

공통 오류 스키마를 정하고 각 API가 어떤 입력 오류와 서버 오류를 반환하는지 문서화해야 한다.
        """,
        "dev_q",
        ["HTTP", "API", "Backend"],
        [
            {
                "author": "dev_m",
                "body": "401과 403은 인증 여부와 권한 여부로 구분해서 이해하면 되겠네요."
            },
            {
                "author": "dev_q",
                "body": "네. 인증되지 않은 상태와 인증은 되었지만 권한이 없는 상태를 구분합니다."
            },
        ],
        4,
    ),

    make_post(
        "chunking-018",
        "Docker 개발 환경에서 의존성 재현하기",
        """
## 컨테이너를 사용하는 이유

Docker는 애플리케이션 실행 환경을 이미지로 정의하고 컨테이너로 실행할 수 있게 한다.

개발자마다 다른 Python 버전이나 시스템 패키지로 인해 발생하는 환경 차이를 줄이는 데 도움이 된다.

## Dockerfile 예시

```dockerfile
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "app.py"]
```

## 빌드와 실행

```bash
docker build -t ai-board .
docker run --env-file .env -p 5000:5000 ai-board
```

이미지 빌드 과정에서 의존성을 설치하고 애플리케이션 파일을 복사한다.

실행 시 환경 변수 파일을 전달해 비밀 설정을 이미지 내부에 포함하지 않도록 한다.

## 캐시 활용

Docker는 명령과 입력 파일이 변경되지 않은 레이어를 재사용할 수 있다.

따라서 requirements.txt를 먼저 복사하고 의존성을 설치한 뒤 소스 코드를 복사하면 소스 코드만 바뀐 경우 패키지 설치 레이어를 재사용할 가능성이 높다.

## 운영 환경 주의 사항

개발 편의를 위한 디버그 설정을 운영 환경에 그대로 적용하지 않는다.

이미지에 .env, 로컬 데이터, Git 기록 등이 포함되지 않도록 .dockerignore를 구성한다.

컨테이너 내부 로그는 표준 출력과 표준 오류로 전달하고 플랫폼의 로그 수집 기능을 활용할 수 있다.
        """,
        "dev_r",
        ["Docker", "DevOps", "Python"],
        [
            {
                "author": "dev_n",
                "body": "requirements.txt를 먼저 복사하는 이유가 Docker 레이어 캐시 때문이라는 점을 알겠습니다."
            },
            {
                "author": "dev_r",
                "body": "맞습니다. 소스 코드 변경만으로 의존성을 다시 설치하지 않게 하려는 구성입니다."
            },
        ],
        3,
    ),

    make_post(
        "chunking-019",
        "검색 결과에 원본 게시글과 댓글 출처를 연결하기",
        """
## 검색 결과와 원본 데이터

벡터 검색 결과에는 임베딩에 사용한 텍스트뿐 아니라 원본 문서의 식별 정보가 필요하다.

검색된 청크가 어떤 게시글이나 댓글에서 생성되었는지 알아야 상세 화면으로 이동하거나 주변 문맥을 추가로 조회할 수 있다.

## 메타데이터 예시

```python
metadata = {
    "record_type": "comment",
    "post_id": "65f000000000000000000001",
    "comment_index": 2,
    "author": "developer_b",
    "created_at": "2026-12-10T10:30:00+00:00",
    "chunk_index": 0,
}
```

게시글 청크라면 record_type을 post로 구분하고 댓글 청크라면 comment로 구분할 수 있다.

댓글은 post_id를 통해 부모 게시글과 연결한다.

## 게시글과 댓글의 검색 정책

질문이 게시글 본문의 개념 설명을 찾는 경우와 댓글의 추가 질문을 찾는 경우는 검색 대상의 중요도가 다를 수 있다.

처음부터 댓글을 게시글 본문에 합쳐 하나의 벡터로 만들기보다 별도 문서로 검색하고 출처를 구분하면 결과를 분석하기 쉽다.

## 검색 후 문맥 확장

짧은 댓글이 검색되었을 때 댓글만 보여주면 질문의 대상이 불분명할 수 있다.

이때 메타데이터의 post_id로 원본 게시글 제목이나 관련 본문 일부를 추가 조회해 함께 제시할 수 있다.

## 중복 노출 관리

같은 게시글에서 여러 청크가 상위 결과에 포함되면 결과 목록이 한 게시글로 채워질 수 있다.

게시글 단위 중복 제한이나 인접 청크 결합을 적용할 수 있지만 적용 전후 검색 지표와 사용자 경험을 비교해야 한다.
        """,
        "dev_s",
        ["RAG", "MongoDB", "Metadata"],
        [
            {
                "author": "dev_o",
                "body": "댓글 검색 결과에 부모 게시글 제목을 함께 보여주면 검색 결과의 맥락이 훨씬 명확해질 것 같습니다."
            },
            {
                "author": "dev_s",
                "body": "맞습니다. 원본 댓글은 독립적으로 찾되 화면에서는 부모 게시글 정보를 보완하는 구조를 생각하고 있습니다."
            },
        ],
        2,
    ),

    make_post(
        "chunking-020",
        "청킹 전략 비교 실험의 기록과 다음 단계",
        """
## 실험 질문

이번 실험의 목적은 어떤 청킹 전략이 모든 문서에서 가장 좋은지 단정하는 것이 아니라 실제 게시글과 댓글 데이터에서 구조 기반 분할이 얼마나 자연스럽게 작동하고 긴 구간에 재귀적 분할이 얼마나 필요한지 확인하는 것이다.

## 비교할 전략

첫 번째 전략은 고정 토큰 길이로 텍스트를 자르는 방식이다.

구현은 단순하지만 제목과 본문, 코드 블록, 문장 경계를 고려하지 못할 수 있다.

두 번째 전략은 문서 구조를 우선 사용한다.

제목, 소제목, 문단, 목록, 코드 블록을 구분하고 각 구조 단위를 우선 청크 후보로 만든다.

세 번째 전략은 구조 기반 분할에 재귀적 분할을 결합한다.

구조 단위가 목표 토큰 수를 초과하는 경우에만 문단, 문장 등 더 작은 단위로 나눈다.

## 실험 데이터 구성

짧은 게시글, 여러 소제목을 가진 게시글, 설명과 코드가 섞인 게시글, 하나의 긴 문단을 가진 게시글을 함께 준비해야 한다.

댓글도 게시글과 별도 문서로 취급하고 짧은 질문부터 긴 기술 설명까지 길이를 다양하게 구성한다.

## 측정 항목

각 게시글과 댓글에 대해 원문 문자 수, 임베딩 입력 토큰 수, 생성된 청크 개수, 청크별 토큰 수를 기록한다.

구조 기반 분할만으로 완료된 문서와 재귀적 분할이 발생한 문서를 구분한다.

## 결과 해석

평균 토큰 수만 보면 소수의 매우 긴 문서가 만드는 문제를 놓칠 수 있다.

중앙값과 상위 분위수, 최댓값을 함께 확인해야 한다.

또한 청크가 지나치게 작아져 검색 문맥이 부족해지는 경우와 너무 커져 관련 없는 내용이 섞이는 경우를 모두 살펴야 한다.

## 다음 단계

먼저 임베딩 모델의 실제 토크나이저로 게시글과 댓글의 길이 분포를 측정한다.

그 결과를 바탕으로 목표 청크 크기와 재귀 분할 기준을 정하고 이후 고정 길이 방식과 구조 기반+재귀 방식의 검색 품질을 동일한 평가 질문으로 비교한다.
        """,
        "dev_t",
        ["RAG", "Experiment", "Chunking"],
        [
            {
                "author": "dev_p",
                "body": "평균뿐 아니라 p90, p95와 최댓값을 같이 보는 것이 긴 문서의 영향을 파악하는 데 중요하겠네요."
            },
            {
                "author": "dev_t",
                "body": "네. 댓글과 게시글의 길이 분포도 따로 집계해서 어떤 레코드 유형에서 재귀 분할이 필요한지 확인하려고 합니다."
            },
            {
                "author": "dev_k",
                "body": "검색 품질 비교에서는 평가 질문과 임베딩 모델을 고정하고 청킹 전략만 바꾸는 실험이 필요하겠습니다."
            },
        ],
        1,
    ),
]


def main():
    """중복을 제외하고 신규 게시글 삽입"""

    seed_keys = [
        post["_seed_key"]
        for post in CHUNKING_TEST_POSTS
    ]

    existing_keys = {
        document["_seed_key"]
        for document in posts_collection.find(
            {"_seed_key": {"$in": seed_keys}},
            {"_seed_key": 1},
        )
    }
    new_posts = [
        post
        for post in CHUNKING_TEST_POSTS
        if post["_seed_key"] not in existing_keys
    ]
    if not new_posts:
        print("추가할 게시글이 없습니다.")
        print("모든 _seed_key가 이미 존재합니다.")
        return
    result = posts_collection.insert_many(new_posts)
    total_comments = sum(
        len(post["comments"])
        for post in new_posts
    )
    print("===== 청킹 실험 데이터 삽입 결과 =====")
    print(f"전체 준비 게시글: {len(CHUNKING_TEST_POSTS)}개")
    print(f"기존 게시글: {len(existing_keys)}개")
    print(f"신규 삽입 게시글: {len(result.inserted_ids)}개")
    print(f"신규 삽입 댓글: {total_comments}개")
    print('dataset_type: "chunking_test"')
if __name__ == "__main__":
    main()
