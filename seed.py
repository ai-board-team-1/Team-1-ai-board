"""data/seed_posts.json을 MongoDB posts 컬렉션에 넣는다. 다시 실행하면 posts를 비우고 새로 넣는다."""
import json

from db import db

with open("data/seed_posts.json", encoding="utf-8") as f:
    posts = json.load(f)

# JSON의 id(정수)를 그대로 _id로 쓴다. 비슷한 글 짝을 이 번호로 기록해 두었기 때문이다.
for post in posts:
    post["_id"] = post.pop("id")

db.posts.drop()
db.posts.insert_many(posts)
# 새 글 번호가 seed 다음 번호부터 이어지게 카운터를 맞춘다
db.counters.replace_one({"_id": "posts"}, {"seq": len(posts)}, upsert=True)
print(f"posts {db.posts.count_documents({})}개 저장")
