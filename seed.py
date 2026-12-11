"""data/seed_posts.json을 MongoDB posts 컬렉션에 넣는다. 다시 실행하면 posts를 비우고 새로 넣는다."""
import json
import os

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
db = MongoClient(os.environ["MONGO_URI"]).get_default_database()

with open("data/seed_posts.json", encoding="utf-8") as f:
    posts = json.load(f)

# JSON의 id("post-001")를 그대로 _id로 쓴다. 비슷한 글 짝을 이 id로 기록해 두었기 때문이다.
for post in posts:
    post["_id"] = post.pop("id")

db.posts.drop()
db.posts.insert_many(posts)
print(f"posts {db.posts.count_documents({})}개 저장")
