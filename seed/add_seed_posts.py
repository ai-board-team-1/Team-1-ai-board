import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone

# 프로젝트 루트 디렉터리를 Python 모듈 검색 경로에 추가
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from database import posts_collection

# 게시글 데이터 생성 함수
def make_post(seed_key, title, body, author, tags, comment_author, comment_body, days_ago):
    created_at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {
        "_seed_key": seed_key,
        "title": title,
        "body": body,
        "author": author,
        "tags": tags,
        "comments": [
            {
                "author": comment_author,
                "body": comment_body,
                "created_at": created_at + timedelta(minutes=30)
            }
        ],
        "created_at": created_at
    }

# 추가 게시글 9개 정의
posts = [
    # 6개 의미 유사 게시글
    make_post("seed-031", "MongoDB Atlas 연결 오류 해결 방법",
              "Flask 프로젝트에서 PyMongo를 사용해 MongoDB Atlas에 연결하려고 합니다. 연결 문자열과 인증 정보를 확인했는데도 연결 오류가 발생합니다. Atlas 연결 설정에서 확인해야 할 항목이 궁금합니다.",
              "student01", ["MongoDB", "Atlas", "PyMongo"],
              "student02", "연결 문자열의 비밀번호와 Network Access의 IP 허용 목록을 확인해 보세요.", 10),

    make_post("seed-032", "PyMongo와 MongoDB 연결 설정 확인",
              "Python 애플리케이션에서 MongoDB Atlas 데이터베이스를 사용하고 있습니다. MongoDB URI의 인증 정보와 네트워크 접근 설정 중 어떤 부분이 연결 실패의 원인이 될 수 있는지 알고 싶습니다.",
              "student02", ["MongoDB", "Atlas", "Python"],
              "student03", "URI의 비밀번호에 특수문자가 있다면 URL 인코딩 여부도 확인해야 합니다.", 9),

    make_post("seed-033", "RAG 문서를 적절한 크기로 분할하는 방법",
              "RAG 시스템을 구현하기 위해 긴 문서를 여러 chunk로 나누려고 합니다. chunk가 너무 작으면 문맥이 끊기고 너무 크면 검색 정확도가 떨어질 수 있다고 이해했습니다. 적절한 분할 기준이 궁금합니다.",
              "student03", ["AI", "RAG", "chunking"],
              "student04", "문장이나 문단의 의미 단위를 기준으로 나누고 검색 결과를 평가해 보세요.", 8),

    make_post("seed-034", "문서 Chunking 크기와 검색 품질",
              "벡터 검색을 위해 문서를 일정한 길이로 분할하려고 합니다. chunk size와 overlap 설정에 따라 검색되는 문맥의 범위가 달라질 것 같습니다. 검색 품질을 높이려면 어떤 기준으로 설정해야 하나요?",
              "student04", ["AI", "RAG", "chunk size"],
              "student05", "질문 유형에 따라 chunk 크기와 overlap을 조정하고 검색 결과를 비교하는 것이 좋습니다.", 7),

    make_post("seed-035", "Embedding 기반 유사도 검색의 원리",
              "사용자의 질문과 게시글을 embedding으로 변환한 다음 벡터 간 유사도를 계산해 관련 게시글을 찾으려고 합니다. 코사인 유사도가 의미적으로 비슷한 문장을 찾는 데 사용되는 이유가 궁금합니다.",
              "student05", ["AI", "Embedding", "Vector Search"],
              "student06", "코사인 유사도는 벡터의 방향을 비교해 의미적으로 가까운 텍스트를 찾는 데 활용됩니다.", 6),

    make_post("seed-036", "벡터 검색에서 문장 간 의미 유사도 계산",
              "RAG 검색 기능을 구현하면서 질문 벡터와 문서 벡터를 비교하려고 합니다. 단어가 다르더라도 의미가 비슷한 문장을 검색하려면 embedding과 벡터 유사도를 어떻게 활용해야 하는지 궁금합니다.",
              "student06", ["AI", "RAG", "Embedding"],
              "student01", "질문과 문서를 같은 embedding 모델로 변환한 뒤 코사인 유사도를 계산할 수 있습니다.", 5),

    # 제목과 본문이 완전히 동일한 중복 게시글 3개
    make_post("seed-037", "RAG에서 chunk size는 어떻게 정하나요?",
              "긴 문서를 일정한 크기의 chunk로 분할한 뒤 embedding을 생성하려고 합니다. chunk size가 너무 크거나 작을 때 검색 품질에 어떤 영향이 있는지 궁금합니다.",
              "student02", ["AI", "RAG", "chunking"],
              "student03", "문서의 길이와 질문 유형에 따라 chunk size를 조정해 보세요.", 4),

    make_post("seed-038", "Embedding은 어떤 역할을 하나요?",
              "Embedding은 텍스트를 숫자 벡터로 변환하는 방식입니다. 의미가 비슷한 문장들이 벡터 공간에서 가까워지는 원리와 검색에서의 활용이 궁금합니다.",
              "student03", ["AI", "embedding", "벡터검색"],
              "student04", "Embedding을 사용하면 텍스트 간 의미적 유사도를 계산할 수 있습니다.", 3),

    make_post("seed-039", "HTTP와 HTTPS의 차이",
              "HTTP는 웹에서 데이터를 주고받는 프로토콜이고 HTTPS는 TLS를 통해 통신을 보호합니다. HTTPS에서 인증서와 암호화가 어떤 역할을 하는지 궁금합니다.",
              "student04", ["네트워크", "HTTP", "HTTPS"],
              "student05", "HTTPS는 TLS를 통해 통신을 보호합니다.", 2),
]
# 추가 게시글 개수 확인
if len(posts) != 9:
    raise ValueError("추가 Seed 데이터는 9개여야 합니다.")

# 추가 seed 데이터의 식별자 조회
seed_keys = [post["_seed_key"] for post in posts]
existing_keys = {
    post["_seed_key"]
    for post in posts_collection.find(
        {"_seed_key": {"$in": seed_keys}},
        {"_seed_key": 1}
    )
}

# 기존에 저장되지 않은 게시글만 선별
new_posts = [
    post for post in posts
    if post["_seed_key"] not in existing_keys
]

# MongoDB에 게시글 일괄 저장
if new_posts:
    result = posts_collection.insert_many(new_posts)
    print(f"{len(result.inserted_ids)}개 게시글 저장 완료!")
else:
    print("추가 Seed 데이터가 이미 저장되어 있습니다.")

# 저장된 게시글 개수 확인
additional_count = posts_collection.count_documents(
    {"_seed_key": {"$in": seed_keys}}
)

total_count = posts_collection.count_documents({})
print(f"추가 Seed 게시글 개수: {additional_count}개")
print(f"전체 게시글 개수: {total_count}개")