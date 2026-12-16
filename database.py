# MongoDB 연결 담당
import os
from dotenv import load_dotenv
from pymongo import MongoClient
# env에 있는 환경변수를 사용하겠다. 
load_dotenv(override=True)
# 환경변수에서 MongoDB 연결 문자열 가져오겠다.
MONGODB_URI = os.getenv("MONGODB_URI")
# 환경변수 확인
if not MONGODB_URI:
    raise ValueError("MONGODB_URI가 설정되지 않았습니다.")
# MongoDB Atlas 연결
client = MongoClient(MONGODB_URI)
# MongoDB 데이터베이스 객체를 선택한다. ai board 선택
db = client["ai_board"]
# 데이터베이스 객체에서 posts 게시글 컬렉션 선택
posts_collection = db["posts"]
# rag 검색용 chunks 컬렉션 선택
chunks_collection = db["chunks"] 
# MCP 도구 호출 기록용 컬렉션"
tool_logs_collection = db["tool_logs"]
# Agent 실행 기록용 컬렉션
agent_runs_collection = db["agent_runs"]
# 비용 상한: 날짜별 사용량 (rate_limit.py)
usage_collection = db["usage_daily"]
# MongoDB 서버에 ping 명령을 보내 연결 상태를 확인한다. 
client.admin.command("ping")
import sys
print("MongoDB 연결 성공!", file=sys.stderr)