"""게시글 삭제 API 오프라인 테스트 (실제 MongoDB·Gemini 없이 실행)

실행:  python -m unittest tests/test_delete_post_offline.py -v
확인하는 것: 게시글을 지우면 그 글의 검색용 조각(chunks)도 같이 지워져서,
화면에서 사라진 글을 RAG가 계속 근거로 쓰는 일이 없어야 한다.
"""
import os
import sys
import types as pytypes
import unittest
from pathlib import Path

import mongomock
from bson import ObjectId

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if getattr(sys.modules.get("database"), "IS_FAKE", False):
    fake_db = sys.modules["database"]
else:
    _db = mongomock.MongoClient()["ai_board_test"]
    fake_db = pytypes.ModuleType("database")
    fake_db.IS_FAKE = True
    for name, coll in {"posts_collection": "posts", "chunks_collection": "chunks", "tool_logs_collection": "tool_logs",
                       "agent_runs_collection": "agent_runs", "usage_collection": "usage_daily"}.items():
        setattr(fake_db, name, _db[coll])
    sys.modules["database"] = fake_db
os.environ.setdefault("GEMINI_API_KEY", "test-key")
os.environ.setdefault("KURE_API_KEY", "test-key")
os.environ.setdefault("GEMINI_MODEL", "test-model")


class DeletePostApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.client = app_module.app.test_client()

    def setUp(self):
        fake_db.posts_collection.delete_many({})
        fake_db.chunks_collection.delete_many({})
        self.post_id = fake_db.posts_collection.insert_one(
            {"title": "삭제할 글", "body": "본문", "comments": [{"body": "댓글"}]}).inserted_id
        self.other_id = fake_db.posts_collection.insert_one({"title": "남을 글", "body": "본문"}).inserted_id
        fake_db.chunks_collection.insert_many([
            {"post_id": str(self.post_id), "record_type": "post", "chunk_text": "본문"},
            {"post_id": str(self.post_id), "record_type": "comment", "chunk_text": "댓글"},
            {"post_id": str(self.other_id), "record_type": "post", "chunk_text": "본문"},
        ])

    def test_deletes_post_and_its_chunks_only(self):
        res = self.client.delete(f"/api/posts/{self.post_id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["deleted_chunks"], 2)
        self.assertIsNone(fake_db.posts_collection.find_one({"_id": self.post_id}))
        self.assertEqual(fake_db.chunks_collection.count_documents({"post_id": str(self.post_id)}), 0)
        # 다른 글과 그 조각은 그대로
        self.assertIsNotNone(fake_db.posts_collection.find_one({"_id": self.other_id}))
        self.assertEqual(fake_db.chunks_collection.count_documents({"post_id": str(self.other_id)}), 1)

    def test_missing_post_is_404_and_deletes_nothing(self):
        res = self.client.delete(f"/api/posts/{ObjectId()}")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(fake_db.chunks_collection.count_documents({}), 3)

    def test_bad_id_is_400(self):
        res = self.client.delete("/api/posts/abc")
        self.assertEqual(res.status_code, 400)

    def test_detail_page_has_delete_button(self):
        html = self.client.get(f"/posts/{self.post_id}").get_data(as_text=True)
        self.assertIn('id="delete-button"', html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
