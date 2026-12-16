"""서비스화 기능 오프라인 테스트 (네트워크·실제 MongoDB·Gemini 없이 실행)

실행:  python -m unittest tests/test_ops_offline.py -v
필요:  pip install mongomock

- 실패 대응: 재시도, 전체 LLM 장애 시 대체 답변, 실행 마감
- 관측: LLM 호출·토큰·지표 저장, 한 줄 JSON 로그
- 비용 상한: 사용자/전체 한도, 토큰 예산, 동시 실행 제한, API 429 응답
"""
import io
import os
import sys
import types as pytypes
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

import mongomock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# --- 실제 MongoDB 대신 메모리 DB를 쓰는 가짜 database 모듈 ---
# (테스트 파일 여러 개가 같이 실행돼도 가짜 DB는 하나만 쓴다)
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
os.environ["GEMINI_MODEL"] = "test-model"

import mcp_tools  # noqa: E402
import agent  # noqa: E402
import rate_limit  # noqa: E402
from google.genai import errors as genai_errors  # noqa: E402

FAKE_SOURCES = {"success": True, "count": 2, "insufficient": False, "results": [
    {"post_id": "6b1bd1cf6860c3fcc30f8589", "title": "교착 상태가 발생하는 네 가지 조건", "score": 0.8},
    {"post_id": "6b1bd1cf6860c3fcc30f8587", "title": "스레드의 공유 자원과 경쟁 상태", "score": 0.5},
]}


class FakeResponse:
    def __init__(self, text="ok", tokens_in=100, tokens_out=20):
        self.text = text
        self.candidates = []
        self.usage_metadata = pytypes.SimpleNamespace(prompt_token_count=tokens_in,
                                                      candidates_token_count=tokens_out,
                                                      thoughts_token_count=None)


def api_error(code):
    return genai_errors.APIError(code, {"error": {"code": code, "message": "fake", "status": "UNAVAILABLE"}})


class GeminiWrapperTest(unittest.TestCase):
    def setUp(self):
        self.usage_token = mcp_tools.CURRENT_USAGE.set(mcp_tools.new_usage())

    def tearDown(self):
        mcp_tools.CURRENT_USAGE.reset(self.usage_token)
        os.environ.pop("FORCE_LLM_ERROR", None)

    def test_counts_calls_and_tokens(self):
        with mock.patch.object(mcp_tools.client.models, "generate_content", return_value=FakeResponse()):
            mcp_tools.gemini_generate(model="m", contents="x")
        u = mcp_tools.CURRENT_USAGE.get()
        self.assertEqual((u["llm_calls"], u["tokens_in"], u["tokens_out"]), (1, 100, 20))

    def test_retries_503_then_succeeds(self):
        calls = [api_error(503), FakeResponse()]

        def fake(**kw):
            item = calls.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        with mock.patch.object(mcp_tools.client.models, "generate_content", side_effect=fake), \
                mock.patch.object(mcp_tools.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            mcp_tools.gemini_generate(model="m", contents="x")
        u = mcp_tools.CURRENT_USAGE.get()
        self.assertEqual((u["llm_calls"], u["llm_retries"], u["llm_errors"]), (2, 1, 1))
        self.assertLessEqual(sleep.call_args[0][0], mcp_tools.LLM_MAX_RETRY_WAIT)

    def test_no_retry_when_deadline_is_near(self):
        token = mcp_tools.CURRENT_DEADLINE.set(mcp_tools.time.monotonic() + 3)
        try:
            with mock.patch.object(mcp_tools.client.models, "generate_content", side_effect=api_error(503)), \
                    mock.patch.object(mcp_tools.time, "sleep") as sleep:
                with self.assertRaises(genai_errors.APIError):
                    mcp_tools.gemini_generate(model="m", contents="x")
            sleep.assert_not_called()
        finally:
            mcp_tools.CURRENT_DEADLINE.reset(token)

    def test_force_all_outage(self):
        os.environ["FORCE_LLM_ERROR"] = "all"
        with self.assertRaises(mcp_tools.ToolError):
            mcp_tools.gemini_generate(model="m", contents="x")


class AgentOutageTest(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("FORCE_LLM_ERROR", None)

    def test_full_llm_outage_gives_fallback_answer(self):
        os.environ["FORCE_LLM_ERROR"] = "all"
        log = io.StringIO()
        with mock.patch.object(agent, "call_tool", return_value=FAKE_SOURCES), redirect_stderr(log):
            r = agent.run_agent("교착 상태가 생기려면 어떤 조건이 필요해?")
        self.assertEqual(r["stopped_by"], "llm_error")
        self.assertIn("일시적으로", r["answer_text"])
        self.assertIn("교착 상태가 발생하는 네 가지 조건", r["answer_text"])
        self.assertNotIn("사용한 tool", r["answer_text"])
        self.assertIn("사용한 tool", r["answer"])            # 기존 필드는 그대로 (test_agent.py 호환)
        self.assertGreaterEqual(r["metrics"]["llm_errors"], 2)
        from bson import ObjectId
        saved = fake_db.agent_runs_collection.find_one({"_id": ObjectId(r["run_id"])})
        self.assertEqual(saved["status"], "done")
        self.assertIn("metrics", saved)
        self.assertIn('"event": "agent_run"', log.getvalue())

    def test_deadline_stops_loop_and_uses_fallback(self):
        # 분류 호출 직후 시간이 다 된 상황: 루프 1회 후 마감으로 멈추고 LLM 없이 대체 답변
        fc = pytypes.SimpleNamespace(name="rag_search", args={"question": "교착"})
        part = pytypes.SimpleNamespace(function_call=fc)
        tool_resp = FakeResponse()
        tool_resp.candidates = [pytypes.SimpleNamespace(content=pytypes.SimpleNamespace(role="model", parts=[part]))]
        classify_resp = FakeResponse(text='{"intent": "qa"}')
        responses = [classify_resp, tool_resp]
        with mock.patch.object(agent, "AGENT_DEADLINE_SEC", 10), \
                mock.patch.object(agent, "gemini_generate", side_effect=lambda **kw: responses.pop(0)), \
                mock.patch.object(agent, "call_tool", return_value=FAKE_SOURCES), \
                mock.patch.object(agent.types, "Content", side_effect=lambda **kw: pytypes.SimpleNamespace(**kw)), \
                mock.patch.object(agent.types.Part, "from_function_response",
                                  side_effect=lambda **kw: pytypes.SimpleNamespace(**kw)), \
                redirect_stderr(io.StringIO()):
            r = agent.run_agent("교착 상태 조건")
        self.assertEqual(r["stopped_by"], "deadline")
        self.assertIn("교착 상태가 발생하는 네 가지 조건", r["answer_text"])

    def test_clean_duplicate_citation(self):
        pid = "6b1bd1cf6860c3fcc30f8589"
        self.assertEqual(agent._clean_citations(f"근거 [{pid} {pid}]"), f"근거 [{pid}]")


class RateLimitTest(unittest.TestCase):
    def setUp(self):
        self.coll = mongomock.MongoClient()["t"]["usage"]
        self.env = mock.patch.dict(os.environ, {"AGENT_DAILY_LIMIT_PER_USER": "2", "AGENT_DAILY_LIMIT_GLOBAL": "3",
                                                "AGENT_DAILY_TOKEN_BUDGET": "1000", "AGENT_MAX_CONCURRENCY": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_user_limit(self):
        rate_limit.check_and_count(self.coll, "ip:a")
        rate_limit.check_and_count(self.coll, "ip:a")
        with self.assertRaises(rate_limit.LimitExceeded) as ctx:
            rate_limit.check_and_count(self.coll, "ip:a")
        self.assertEqual(ctx.exception.code, "USER_LIMIT")
        self.assertGreater(ctx.exception.retry_after, 0)

    def test_global_limit(self):
        for user in ("ip:a", "ip:b", "ip:c"):
            rate_limit.check_and_count(self.coll, user)
        with self.assertRaises(rate_limit.LimitExceeded) as ctx:
            rate_limit.check_and_count(self.coll, "ip:d")
        self.assertEqual(ctx.exception.code, "GLOBAL_LIMIT")

    def test_token_budget(self):
        rate_limit.check_and_count(self.coll, "ip:a")
        rate_limit.add_tokens(self.coll, "ip:a", 1500)
        with self.assertRaises(rate_limit.LimitExceeded) as ctx:
            rate_limit.check_and_count(self.coll, "ip:b")
        self.assertEqual(ctx.exception.code, "TOKEN_BUDGET")

    def test_concurrency(self):
        with rate_limit.concurrency_slot():
            with self.assertRaises(rate_limit.LimitExceeded) as ctx:
                with rate_limit.concurrency_slot():
                    pass
        self.assertEqual(ctx.exception.status, 503)
        with rate_limit.concurrency_slot():  # 끝나면 자리가 돌아온다
            pass


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module
        cls.client = app_module.app.test_client()

    def setUp(self):
        fake_db.usage_collection.delete_many({})

    def test_429_after_daily_limit(self):
        fake = {"answer": "a", "answer_text": "a", "metrics": {"tokens_total": 10}}
        with mock.patch.dict(os.environ, {"AGENT_DAILY_LIMIT_PER_USER": "1"}), \
                mock.patch.object(self.app_module, "run_agent", return_value=fake):
            first = self.client.post("/api/agent/run", json={"request": "교착 상태"})
            second = self.client.post("/api/agent/run", json={"request": "교착 상태"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.headers["X-RateLimit-Remaining"], "0")
        self.assertEqual(second.status_code, 429)
        self.assertEqual(second.get_json()["error_code"], "USER_LIMIT")
        self.assertIn("Retry-After", second.headers)

    def test_tokens_are_added_after_run(self):
        fake = {"answer": "a", "answer_text": "a", "metrics": {"tokens_total": 321}}
        with mock.patch.object(self.app_module, "run_agent", return_value=fake):
            self.client.post("/api/agent/run", json={"request": "교착 상태"})
        g = fake_db.usage_collection.find_one({"_id": f"{rate_limit.today()}:__global__"})
        self.assertEqual(g["tokens"], 321)


if __name__ == "__main__":
    unittest.main(verbosity=2)
