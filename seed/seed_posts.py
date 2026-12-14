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

        "_seed_key": seed_key, # str 또는 int

        "title": title, #str

        "body": body, #str

        "author": author, #str  

        "tags": tags,  # list[str]

# list[dict]

        "comments": [

            {

                "author": comment_author, #str

                "body": comment_body, #str

                "created_at": created_at + timedelta(minutes=30) #datetime

            }

        ],

        "created_at": created_at #datetime

    }



# 게시글 30개 정의

posts = [

# 1. 정글 학습 Q&A

    make_post("seed-001", "Python 리스트와 튜플의 차이",

              "리스트는 요소를 추가하거나 수정할 수 있는 가변 자료형이고 튜플은 생성 후 요소를 변경할 수 없는 불변 자료형입니다. 두 자료형의 사용 목적과 차이를 알고 싶습니다.",

              "student01", ["Python", "자료구조"],

              "student02", "데이터를 수정해야 한다면 리스트를 사용하고 변경하지 않을 데이터라면 튜플을 사용하면 됩니다.", 30),



    make_post("seed-002", "Python 얕은 복사와 깊은 복사",

              "얕은 복사는 내부 객체의 참조를 공유할 수 있고 깊은 복사는 내부 객체까지 재귀적으로 복사합니다. 중첩 리스트에서 두 방식의 차이가 궁금합니다.",

              "student02", ["Python", "복사", "메모리"],

              "student03", "copy 모듈의 copy와 deepcopy를 중첩 리스트로 비교해 보세요.", 29),



    make_post("seed-003", "시간 복잡도 O(n log n)의 의미",

              "알고리즘을 공부하면서 O(n), O(log n), O(n log n)이라는 시간 복잡도를 접했습니다. 입력 데이터가 증가할 때 각 복잡도의 실행 시간이 어떻게 달라지는지 궁금합니다.",

              "student03", ["알고리즘", "시간복잡도"],

              "student01", "O(n log n)은 입력 크기 n이 커질 때 실행 시간이 n log n 비율로 늘어난다는 뜻이야. n이 2배가 되면 대략 2배 정도로 늘지만, 로그 항 때문에 정확한 2배보다 조금 더 늘 수 있어. 병합 정렬과 힙 정렬은 배열을 나누어 정렬한 뒤 합치기 때문에 이 복잡도가 나와. 참고로 O(n)은 약 2배, O(log n)은 약 1단계만 늘어나는 식이야.", 28),



    make_post("seed-004", "Python 가변 객체와 불변 객체",

              "정수와 문자열은 불변 객체이고 리스트와 딕셔너리는 가변 객체라고 배웠습니다. 함수의 인자로 전달한 리스트를 함수 내부에서 수정하면 외부 변수에도 영향을 주는 이유가 궁금합니다.",

              "student04", ["Python", "객체", "메모리"],

              "student05", "리스트 객체 자체를 공유하기 때문에 내부 요소를 수정하면 호출한 쪽에서도 변경 결과가 보입니다.", 27),



    make_post("seed-005", "재귀 함수의 종료 조건과 호출 스택",

              "재귀 함수는 자기 자신을 다시 호출하는 함수입니다. 종료 조건이 없으면 호출이 계속 쌓이는 이유와 호출 스택 및 RecursionError의 관계를 알고 싶습니다.",

              "student05", ["Python", "재귀", "자료구조"],

              "student06", "재귀 호출마다 스택 프레임이 생성되므로 호출이 과도하게 쌓이면 재귀 깊이 제한에 도달합니다.", 26),



    make_post("seed-006", "Git merge와 rebase의 차이",

              "여러 브랜치에서 작업한 내용을 합칠 때 merge와 rebase를 사용할 수 있습니다. 두 방식의 커밋 이력 차이와 협업 시 주의할 점을 알고 싶습니다.",

              "student06", ["Git", "협업"],

              "student01", "merge는 병합 커밋을 만들 수 있고 rebase는 커밋을 새로운 기준 위에 다시 적용합니다.", 25),



# 2. 알고리즘 스터디

    make_post("seed-007", "DFS와 BFS의 탐색 순서",

              "DFS는 깊이를 우선으로 탐색하고 BFS는 가까운 노드부터 탐색합니다. 각각 스택과 큐를 사용하는 이유와 적합한 문제 유형이 궁금합니다.",

              "student01", ["알고리즘", "DFS", "BFS"],

              "student03", "무가중치 그래프에서 최단 경로를 구할 때 BFS를 사용할 수 있습니다.", 24),



    make_post("seed-008", "다익스트라 알고리즘과 음수 가중치",

              "다익스트라 알고리즘은 현재까지 발견한 최단 거리가 가장 짧은 노드를 선택합니다. 음수 가중치가 존재하면 이 방식이 올바른 최단 거리를 보장하지 못하는 이유가 궁금합니다.",

              "student02", ["알고리즘", "그래프", "다익스트라"],

              "student04", "음수 간선이 있는 그래프에서는 벨만-포드 알고리즘을 고려할 수 있습니다.", 23),



    make_post("seed-009", "동적 계획법과 메모이제이션",

              "피보나치 수열을 단순 재귀로 구현하면 같은 계산이 반복됩니다. 메모이제이션이 중복 계산을 줄이는 원리와 동적 계획법의 관계를 알고 싶습니다.",

              "student03", ["알고리즘", "DP", "메모이제이션"],

              "student05", "이미 계산한 결과를 저장해 두었다가 같은 입력이 들어오면 재사용하는 방식입니다.", 22),



    make_post("seed-010", "이진 탐색의 조건과 시간 복잡도",

              "이진 탐색은 탐색 범위를 절반씩 줄이는 알고리즘입니다. 정렬된 데이터가 필요한 이유와 left, right, mid를 갱신하는 방법이 궁금합니다.",

              "student04", ["알고리즘", "이진탐색"],

              "student06", "탐색 범위가 매번 절반으로 줄어들기 때문에 시간 복잡도는 O(log n)입니다.", 21),



    make_post("seed-011", "백트래킹과 DFS의 관계",

              "백트래킹 문제를 풀 때 DFS를 사용하는 경우가 많습니다. DFS와 백트래킹이 같은 개념인지, 가지치기는 어떤 역할을 하는지 알고 싶습니다.",

              "student05", ["알고리즘", "DFS", "백트래킹"],

              "student01", "DFS는 탐색 방식이고 백트래킹은 조건에 맞지 않는 경로를 중단하는 문제 해결 기법입니다.", 20),



    make_post("seed-012", "그리디 알고리즘은 항상 최적해를 보장할까?",

              "그리디 알고리즘은 매 단계에서 가장 좋아 보이는 선택을 합니다. 지역적으로 최선인 선택이 전체 최적해로 이어지지 않는 사례와 적용 조건이 궁금합니다.",

              "student06", ["알고리즘", "그리디"],

              "student02", "모든 문제에서 최적해를 보장하지 않으므로 탐욕 선택 속성과 최적 부분 구조를 확인해야 합니다.", 19),



# 3. 운영체제

    make_post("seed-013", "프로세스와 스레드의 차이",

              "프로세스는 실행 중인 프로그램이고 스레드는 프로세스 내부의 실행 흐름입니다. 메모리 공간을 공유하는 범위와 자원 관리 측면의 차이가 궁금합니다.",

              "student01", ["운영체제", "프로세스", "스레드"],

              "student02", "스레드는 같은 프로세스의 코드, 데이터, 힙 영역을 공유하고 스택은 개별적으로 가집니다.", 18),



    make_post("seed-014", "문맥 교환(Context Switching)이란?",

              "CPU가 실행 중인 프로세스나 스레드를 바꿀 때 문맥 교환이 발생합니다. 레지스터와 프로그램 카운터를 저장하고 복원하는 이유가 궁금합니다.",

              "student02", ["운영체제", "문맥교환", "CPU"],

              "student03", "중단된 작업을 나중에 이어서 실행하기 위해 현재 실행 상태를 저장하고 복원합니다.", 17),



    make_post("seed-015", "스레드의 공유 자원과 경쟁 상태",

              "여러 스레드가 같은 변수에 동시에 접근하면 예상하지 못한 결과가 발생할 수 있습니다. 경쟁 상태가 발생하는 조건과 뮤텍스의 역할을 알고 싶습니다.",

              "student03", ["운영체제", "스레드", "동시성"],

              "student04", "공유 자원에 접근하는 임계 영역을 뮤텍스로 보호할 수 있습니다.", 16),



    make_post("seed-016", "가상 메모리와 페이지 테이블",

              "가상 메모리는 프로세스마다 독립적인 주소 공간을 제공합니다. 가상 주소를 물리 주소로 변환하는 과정과 페이지 테이블의 역할이 궁금합니다.",

              "student04", ["운영체제", "가상메모리", "페이징"],

              "student05", "페이지 테이블은 가상 페이지와 물리 프레임의 대응 관계를 관리합니다.", 15),



    make_post("seed-017", "교착 상태가 발생하는 네 가지 조건",

              "교착 상태는 여러 프로세스가 서로 자원을 기다리며 진행하지 못하는 상태입니다. 상호 배제, 점유와 대기, 비선점, 순환 대기의 의미를 정리하고 싶습니다.",

              "student05", ["운영체제", "교착상태"],

              "student06", "네 가지 조건이 동시에 성립해야 교착 상태가 발생할 수 있습니다.", 14),



    make_post("seed-018", "CPU 스케줄링 알고리즘 비교",

              "FCFS, SJF, Round Robin 스케줄링의 차이가 궁금합니다. 응답 시간과 대기 시간 관점에서 각 알고리즘의 장단점을 알고 싶습니다.",

              "student06", ["운영체제", "스케줄링", "CPU"],

              "student01", "Round Robin은 시간 할당량을 사용해 프로세스에 CPU를 번갈아 할당합니다.", 13),



# 4. 네트워크

    make_post("seed-019", "HTTP와 HTTPS의 차이",

              "HTTP는 웹에서 데이터를 주고받는 프로토콜이고 HTTPS는 TLS를 통해 통신을 보호합니다. HTTPS에서 인증서와 암호화가 어떤 역할을 하는지 궁금합니다.",

              "student01", ["네트워크", "HTTP", "HTTPS"],

              "student02", "TLS는 통신 상대 인증과 전송 데이터의 기밀성 및 무결성을 제공합니다.", 12),



    make_post("seed-020", "TCP와 UDP의 차이",

              "TCP는 연결 지향적이고 UDP는 비연결형 프로토콜입니다. 신뢰성, 순서 보장, 속도 측면에서 어떤 차이가 있는지 알고 싶습니다.",

              "student02", ["네트워크", "TCP", "UDP"],

              "student03", "TCP는 재전송과 순서 제어를 제공하지만 UDP는 기본적으로 제공하지 않습니다.", 11),



    make_post("seed-021", "DNS는 도메인을 어떻게 IP 주소로 변환할까?",

              "브라우저에서 도메인을 입력하면 DNS 조회가 발생합니다. 로컬 캐시와 DNS 서버를 거쳐 IP 주소를 찾는 과정을 알고 싶습니다.",

              "student03", ["네트워크", "DNS"],

              "student04", "DNS 캐시에 결과가 있으면 외부 DNS 서버에 다시 질의하지 않을 수 있습니다.", 10),



    make_post("seed-022", "쿠키와 세션의 차이",

              "HTTP는 기본적으로 상태를 유지하지 않는 프로토콜입니다. 쿠키와 세션이 사용자 상태를 유지하는 방식과 데이터 저장 위치가 궁금합니다.",

              "student04", ["네트워크", "HTTP", "쿠키", "세션"],

              "student05", "쿠키는 주로 클라이언트에 저장하고 세션 데이터는 일반적으로 서버에서 관리합니다.", 9),



    make_post("seed-023", "REST API에서 GET과 POST의 차이",

              "GET은 리소스를 조회하고 POST는 데이터를 제출하거나 새로운 리소스를 생성할 때 사용합니다. 요청 본문과 멱등성 측면의 차이를 알고 싶습니다.",

              "student05", ["네트워크", "REST API", "HTTP"],

              "student06", "GET은 일반적으로 조회에 사용하고 POST는 요청 본문에 데이터를 담아 전달할 수 있습니다.", 8),



    make_post("seed-024", "브라우저에 URL을 입력하면 어떤 일이 일어날까?",

              "URL 입력 이후 DNS 조회, TCP 연결, TLS 협상, HTTP 요청과 응답, 브라우저 렌더링이 진행된다고 배웠습니다. 전체 실행 순서를 정리하고 싶습니다.",

              "student06", ["네트워크", "HTTP", "브라우저"],

              "student01", "HTTPS에서는 TCP 연결 이후 TLS 핸드셰이크를 거쳐 HTTP 통신을 시작합니다.", 7),



# 5. AI 기술 및 프로젝트 회고

    make_post("seed-025", "RAG에서 chunk size는 어떻게 정하나요?",

              "긴 문서를 일정한 크기의 chunk로 분할한 뒤 embedding을 생성하려고 합니다. chunk size가 너무 크거나 작을 때 검색 품질에 어떤 영향이 있는지 궁금합니다.",

              "student01", ["AI", "RAG", "chunking"],

              "student02", "문서의 의미 단위를 고려하고 실제 질문으로 검색 결과를 평가하면서 조정하는 것이 좋습니다.", 6),



    make_post("seed-026", "Embedding은 어떤 역할을 하나요?",

              "Embedding은 텍스트를 숫자 벡터로 변환하는 방식입니다. 의미가 비슷한 문장들이 벡터 공간에서 가까워지는 원리와 검색에서의 활용이 궁금합니다.",

              "student02", ["AI", "embedding", "벡터검색"],

              "student03", "질문과 문서의 embedding을 비교해 의미적으로 유사한 문서를 찾을 수 있습니다.", 5),



    make_post("seed-027", "RAG와 파인튜닝의 차이",

              "RAG는 외부 문서를 검색해 LLM에 제공하고 파인튜닝은 모델의 가중치를 학습합니다. 최신 지식 반영과 비용 측면에서 어떤 방식을 선택해야 하는지 궁금합니다.",

              "student03", ["AI", "RAG", "파인튜닝"],

              "student04", "자주 바뀌는 외부 지식은 RAG로 제공하는 것이 관리하기 편리할 수 있습니다.", 4),



    make_post("seed-028", "MCP Client와 MCP Server의 역할",

              "MCP는 AI 애플리케이션과 외부 도구 및 데이터 소스를 연결하는 프로토콜입니다. MCP Client와 MCP Server가 각각 어떤 역할을 담당하는지 궁금합니다.",

              "student04", ["AI", "MCP", "Agent"],

              "student05", "Client는 Server와 통신하고 Server는 도구와 리소스 등을 제공합니다.", 3),



    make_post("seed-029", "Agent와 일반적인 LLM 호출의 차이",

              "일반적인 LLM 호출은 질문에 대한 답변을 생성합니다. Agent는 요청을 분석하고 필요한 도구를 선택해 실행할 수 있다고 이해했습니다. 두 방식의 실행 흐름이 궁금합니다.",

              "student05", ["AI", "Agent", "LLM"],

              "student06", "Agent는 도구 실행 결과를 확인하고 추가 작업을 결정하는 단계를 포함할 수 있습니다.", 2),



    make_post("seed-030", "AI 게시판 도우미 프로젝트 회고",

              "Flask와 MongoDB를 이용해 게시판을 만들고 RAG, MCP, Agent를 연결하는 프로젝트를 진행하고 있습니다. 게시판 CRUD 구현과 AI 기능을 통합할 때 데이터 구조를 처음부터 고려해야 하는 이유를 정리하고 싶습니다.",

              "student06", ["프로젝트", "회고", "RAG", "MCP", "Agent"],

              "student01", "게시글 ID와 원본 문서 정보를 일관되게 관리하면 RAG 검색 결과를 게시글 상세 화면과 연결하기 편리합니다.", 1),


    # 6. RAG / MongoDB 유사 질문 테스트 데이터
    make_post(
        "seed-031", "Flask에서 PyMongo로 MongoDB Atlas 연결하기",
        "Flask 애플리케이션에서 PyMongo 클라이언트를 사용해 MongoDB Atlas에 접속하려고 합니다. 환경변수에 저장한 연결 URI를 불러오고 데이터베이스와 컬렉션을 선택하는 방법이 궁금합니다.",
        "student02", ["Flask", "MongoDB", "PyMongo", "연결"],
        "student03", "환경변수에서 URI를 읽고 MongoClient로 연결한 뒤 데이터베이스와 컬렉션을 선택하면 됩니다.", 12
    ),
    make_post(
        "seed-032", "Flask 서버의 MongoDB 접속 오류 해결",
        "Python Flask 서버에서 클라우드 MongoDB에 연결할 때 인증 또는 연결 오류가 발생합니다. PyMongo 연결 문자열, 계정 비밀번호, 네트워크 접근 허용 설정 중 무엇을 확인해야 하나요?",
        "student03", ["Flask", "MongoDB", "PyMongo", "오류"],
        "student04", "Atlas 연결 URI의 사용자 인증 정보와 Network Access 허용 목록을 함께 확인해 보세요.", 11
    ),
    make_post(
        "seed-033", "RAG 문서를 나누는 chunk 크기와 검색 품질",
        "RAG 시스템에서 긴 문서를 작은 단위로 분할해 벡터 검색에 사용하려고 합니다. chunk 크기가 너무 크거나 작으면 질문과 관련된 문맥을 찾는 데 어떤 문제가 생기나요?",
        "student04", ["AI", "RAG", "chunking", "검색"],
        "student05", "너무 작으면 문맥이 끊기고 너무 크면 검색 결과에 불필요한 내용이 포함될 수 있습니다.", 10
    ),
    make_post(
        "seed-034", "RAG 검색을 위한 문서 분할 기준 정하기",
        "검색 증강 생성에서 문서를 chunk로 분리할 때 적절한 길이를 정하는 기준이 궁금합니다. 문장이나 문단 단위 분할과 고정 토큰 길이 분할 중 어떤 방식이 검색 결과에 유리한가요?",
        "student05", ["AI", "RAG", "chunking", "벡터검색"],
        "student06", "문서의 구조와 질문 유형을 고려해 분할하고 실제 검색 결과로 비교 평가하는 것이 좋습니다.", 9
    ),
    make_post(
        "seed-035", "Embedding 유사도로 관련 문서 찾기",
        "사용자 질문과 게시글 본문을 각각 임베딩 벡터로 변환한 뒤 코사인 유사도를 계산하면 의미가 가까운 문서를 찾을 수 있나요? 검색 결과의 유사도 점수는 어떻게 해석해야 하나요?",
        "student06", ["AI", "Embedding", "벡터검색", "RAG"],
        "student01", "같은 임베딩 모델로 벡터를 만들고 코사인 유사도 등으로 가까운 문서를 정렬할 수 있습니다.", 8
    ),
    make_post(
        "seed-036", "문장 표현이 달라도 의미 기반 검색이 가능한가요?",
        "게시글에 'DB 접속이 안 됩니다'라고 작성되어 있고 검색 질문은 'MongoDB 연결 오류를 어떻게 해결하나요?'인 경우처럼 단어가 달라도 의미가 비슷한 문서를 찾고 싶습니다. Embedding 검색이 이 문제를 해결할 수 있나요?",
        "student01", ["AI", "Embedding", "시맨틱검색", "RAG"],
        "student02", "키워드가 정확히 일치하지 않아도 문장 의미를 벡터 공간에서 비교해 관련 문서를 찾을 수 있습니다.", 7
    ),

    # 7. 기존 게시글과 동일한 콘텐츠: 중복 검사 테스트용
    make_post(
        "seed-037", "RAG에서 chunk size는 어떻게 정하나요?",
        "긴 문서를 일정한 크기의 chunk로 분할한 뒤 embedding을 생성하려고 합니다. chunk size가 너무 크거나 작을 때 검색 품질에 어떤 영향이 있는지 궁금합니다.",
        "student03", ["AI", "RAG", "chunking", "중복테스트"],
        "student04", "기존 게시글과 제목 및 본문이 동일한지 비교해 보세요.", 6
    ),
    make_post(
        "seed-038", "Embedding은 어떤 역할을 하나요?",
        "Embedding은 텍스트를 숫자 벡터로 변환하는 방식입니다. 의미가 비슷한 문장들이 벡터 공간에서 가까워지는 원리와 검색에서의 활용이 궁금합니다.",
        "student04", ["AI", "embedding", "벡터검색", "중복테스트"],
        "student05", "기존 게시글과 동일한 내용이므로 중복 검사 결과에 포함되어야 합니다.", 5
    ),
    make_post(
        "seed-039", "HTTP와 HTTPS의 차이",
        "HTTP는 웹에서 데이터를 주고받는 프로토콜이고 HTTPS는 TLS를 통해 통신을 보호합니다. HTTPS에서 인증서와 암호화가 어떤 역할을 하는지 궁금합니다.",
        "student05", ["네트워크", "HTTP", "HTTPS", "중복테스트"],
        "student06", "제목과 본문이 기존 게시글과 동일한지 확인해 보세요.", 4
    ),

]





# 게시글 개수 확인

if len(posts) < 39:

    raise ValueError("Seed 데이터는 최소 39개가 필요합니다.")



# 기존 seed 데이터의 식별자 조회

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

    print("모든 Seed 데이터가 이미 저장되어 있습니다.")



# 저장된 게시글 개수 확인

seed_count = posts_collection.count_documents(

    {"_seed_key": {"$in": seed_keys}}

)



total_count = posts_collection.count_documents({})



print(f"Seed 게시글 개수: {seed_count}개")

print(f"전체 게시글 개수: {total_count}개")


