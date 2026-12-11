import os
from dotenv import load_dotenv
from pymongo import MongoClient
# env에 있는 환경변수를 사용하겠다. 
load_dotenv()
# 환경변수에서 MongoDB 연결 문자열을 가져와서 MongoClient 객체 생성하겠다. 
client = MongoClient(os.getenv("MONGODB_URL"))
# MongoDB 데이터베이스 객체를 선택한다. ai board 선택
db = client["ai_board"]
# 데이터베이스 객체에서 posts 컬렉션 선택
posts_collections = db["posts"]
# MongoDB 서버에 ping 명령을 보내 연결 상태를 확인한다. 
client.admin.command("ping")
# 연결 확인
print("MongoDB 연결 성공!")