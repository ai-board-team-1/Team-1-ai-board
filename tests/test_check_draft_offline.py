"""9단계 "AI로 점검" 오프라인 테스트 (가짜 tool·가짜 LLM, 메모리 DB)

실행:  python -m unittest tests/test_check_draft_offline.py -v
확인:  6개 항목이 항상 채워지는지 / 중복 초안·새 초안 / LLM 실패 시 대체 결과 / 글을 저장하지 않는지 / API 입력 검증
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ops_offline import fake_db, FakeResponse  # noqa: E402  (가짜 database 모듈을 먼저 등록)
import agent  # noqa: E402

DUP_ID = "6b1bd1cf6860c3fcc30f8601"
SIM_ID = "6b1bd1cf6860c3fcc30f8602"
POSTS = {
    DUP_ID: {"id": DUP_ID, "title": "RAG에서 chunk size는 어떻게 정하나요?", "body": "chunk size가 검색 품질에 주는 영향",
             "tags": ["AI", "RAG", "chunking"], "comments": [{"body": "a"}, {"body": "b"}]},
    SIM_ID: {"id": SIM_ID, "title": "임베딩 모델 고르는 기준", "body": "임베딩 모델 비교", "tags": ["Embedding"], "comments": []},
}


def fake_tools(duplicate=True, tags_ok=True):
    def call(name, args):
        if name == "detect_duplicate":
            matches = [{"id": DUP_ID, "title": POSTS[DUP_ID]["title"], "raw_exact": False, "normalized_exact": False,
                        "hash_match": False, "similarity": 0.91}] if duplicate else []
            return {"success": True, "is_duplicate": duplicate, "count": len(matches), "matches": matches}
        if name == "rag_search":
            return {"success": True, "count": 2, "insufficient": False, "results": [
                {"post_id": DUP_ID, "title": POSTS[DUP_ID]["title"], "score": 0.82 if duplicate else 0.2, "snippet": "..."},
                {"post_id": SIM_ID, "title": POSTS[SIM_ID]["title"], "score": 0.45 if duplicate else 0.1, "snippet": "..."},
            ]}
        if name == "get_post":
            return {"success": True, "count": 1, "post": dict(POSTS[args["post_id"]])}
        if name == "suggest_tags":
            if not tags_ok:
                return {"success": False, "error_code": "LLM_ERROR", "error": "fake"}
            return {"success": True, "count": 3, "tags": ["RAG", "chunking", "검색품질"]}
        raise AssertionError(name)
    return call


def judge_response(payload):
    return lambda **kw: FakeResponse(text=json.dumps(payload, ensure_ascii=False))


REQUIRED = ["duplicate", "related_posts", "suggestion", "improved_titles", "suggested_tags", "used_tools"]


class CheckDraftTest(unittest.TestCase):
    def run_check(self, tools, llm, title="RAG 청크 크기 정하는 기준", body="청크를 크게 자르면 검색이 이상해져요"):
        before = fake_db.posts_collection.count_documents({})
        with mock.patch.object(agent, "call_tool", side_effect=tools), \
                mock.patch.object(agent, "gemini_generate", side_effect=llm), redirect_stderr(io.StringIO()):
            r = agent.check_draft(title, body, ["RAG"])
        self.assertEqual(fake_db.posts_collection.count_documents({}), before, "점검은 글을 저장하면 안 된다")
        for key in REQUIRED:
            self.assertIn(key, r)
        self.assertTrue(r["improved_titles"])
        return r

    def test_duplicate_draft(self):
        r = self.run_check(fake_tools(duplicate=True), judge_response({
            "duplicate_likelihood": "high", "duplicate_reason": "같은 질문이 있습니다.",
            "suggestion": "comment_existing", "suggestion_reason": "댓글로 물어보세요.", "target_post_id": DUP_ID,
            "improved_titles": ["RAG 청크 크기가 검색 품질에 주는 영향"], "related_post_ids": [DUP_ID, SIM_ID]}))
        self.assertEqual(r["duplicate"]["likelihood"], "high")
        self.assertEqual(r["suggestion"]["type"], "comment_existing")
        self.assertEqual(r["suggestion"]["target_url"], f"/posts/{DUP_ID}")
        self.assertEqual(r["related_posts"][0]["post_id"], DUP_ID)
        self.assertEqual(r["used_tools"], ["detect_duplicate", "rag_search", "get_post", "suggest_tags"])
        self.assertTrue(r["ai_judgment"])

    def test_new_draft(self):
        r = self.run_check(fake_tools(duplicate=False), judge_response({
            "duplicate_likelihood": "low", "duplicate_reason": "겹치는 글이 없습니다.",
            "suggestion": "new_post", "suggestion_reason": "새 글로 올리세요.",
            "improved_titles": ["WebSocket heartbeat 간격 정하는 법", "ping/pong 주기 질문"], "related_post_ids": []}),
            title="웹소켓 끊김", body="WebSocket이 30초마다 끊겨요. heartbeat 간격은?")
        self.assertEqual(r["duplicate"]["likelihood"], "low")
        self.assertEqual(r["suggestion"]["type"], "new_post")
        self.assertEqual(r["related_posts"], [])   # 점수가 낮은 검색 결과는 관련 글로 보여 주지 않는다
        self.assertEqual(len(r["improved_titles"]), 2)

    def test_llm_cannot_lower_tool_found_duplicate(self):
        tools = fake_tools(duplicate=True)

        def exact(name, args):
            res = tools(name, args)
            if name == "detect_duplicate":
                res["matches"][0]["hash_match"] = True
            return res
        r = self.run_check(exact, judge_response({
            "duplicate_likelihood": "low", "duplicate_reason": "x", "suggestion": "new_post",
            "suggestion_reason": "x", "improved_titles": ["t"]}))
        self.assertEqual(r["duplicate"]["likelihood"], "high")
        self.assertEqual(r["suggestion"]["type"], "comment_existing")

    def test_llm_failure_still_fills_six_items(self):
        def broken(**kw):
            raise RuntimeError("LLM down")
        r = self.run_check(fake_tools(duplicate=True, tags_ok=False), broken)
        self.assertFalse(r["ai_judgment"])
        self.assertTrue(r["notice"])
        self.assertEqual(r["duplicate"]["likelihood"], "medium")      # tool 결과 기준
        self.assertEqual(r["improved_titles"], ["RAG 청크 크기 정하는 기준"])  # 원래 제목
        self.assertEqual(r["suggested_tags"], ["AI", "RAG", "chunking"])     # 비슷한 글 태그로 대체
        self.assertTrue(r["related_posts"])

    def test_invalid_target_from_llm_is_ignored(self):
        r = self.run_check(fake_tools(duplicate=False), judge_response({
            "duplicate_likelihood": "medium", "duplicate_reason": "x", "suggestion": "comment_existing",
            "suggestion_reason": "x", "target_post_id": "ffffffffffffffffffffffff", "improved_titles": ["t"]}))
        self.assertEqual(r["suggestion"]["type"], "new_post")
        self.assertIsNone(r["suggestion"]["target_url"])

    def test_run_is_logged(self):
        from bson import ObjectId
        r = self.run_check(fake_tools(), judge_response({
            "duplicate_likelihood": "medium", "duplicate_reason": "x", "suggestion": "new_post",
            "suggestion_reason": "x", "improved_titles": ["t"]}))
        saved = fake_db.agent_runs_collection.find_one({"_id": ObjectId(r["run_id"])})
        self.assertEqual(saved["intent"], "check_draft")
        self.assertEqual(saved["status"], "done")
        self.assertIn("metrics", saved)


class CheckDraftApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module
        cls.client = app_module.app.test_client()

    def setUp(self):
        fake_db.usage_collection.delete_many({})

    def test_requires_body(self):
        res = self.client.post("/api/agent/check-draft", json={"title": "제목만"})
        self.assertEqual(res.status_code, 400)

    def test_accepts_comma_tags_and_returns_result(self):
        fake = {"duplicate": {}, "metrics": {"tokens_total": 5}}
        with mock.patch.object(self.app_module, "check_draft", return_value=fake) as called:
            res = self.client.post("/api/agent/check-draft",
                                   json={"title": "t", "body": "본문", "tags": "Python, Flask"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(called.call_args[0][2], ["Python", "Flask"])

    def test_error_keeps_json_shape(self):
        with mock.patch.object(self.app_module, "check_draft", side_effect=RuntimeError("x")):
            res = self.client.post("/api/agent/check-draft", json={"title": "t", "body": "본문"})
        self.assertEqual(res.status_code, 500)
        self.assertIn("error", res.get_json())

    def test_create_page_has_check_button(self):
        html = self.client.get("/create").get_data(as_text=True)
        self.assertIn('id="check-button"', html)
        self.assertIn("/api/agent/check-draft", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
