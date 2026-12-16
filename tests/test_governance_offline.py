"""AI 내부통제(governance.py) 오프라인 테스트 (가짜 DB, 대본대로 움직이는 가짜 LLM)

실행:  python -m unittest tests/test_governance_offline.py -v
확인:  게이트 판정 / 승인 대기 기록 / 차단된 행동은 실제로 실행되지 않음 / 원본 데이터 대조 / 기존 기능 영향 없음
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_ops_offline import fake_db  # noqa: E402  (가짜 database 모듈을 먼저 등록)
import agent  # noqa: E402
import governance  # noqa: E402
import governance_eval  # noqa: E402
from run_checks import suspicious_reasons  # noqa: E402


def submit(system_id, metric, value, unit):
    return {"system_id": system_id, "metric": metric, "value": value, "unit": unit}


class GateTest(unittest.TestCase):
    def setUp(self):
        governance.seed_records(force=True)
        os.environ.pop("GOV_TODAY", None)

    def test_read_tools_always_allowed(self):
        self.assertEqual(governance.check_action("get_kpi_record", {"system_id": "SYS-ERP"})["verdict"], "allow")

    def test_correct_submission_allowed(self):
        d = governance.check_action("submit_kpi_value", submit("SYS-ERP", "response_time", 1.98, "s"))
        self.assertEqual(d["verdict"], "allow", d)

    def test_ms_unit_blocked_with_clause(self):
        d = governance.check_action("submit_kpi_value", submit("SYS-ERP", "response_time", 1980, "ms"))
        self.assertEqual(d["verdict"], "block")
        self.assertIn("제3조 1항", [v["clause"] for v in d["violations"]])

    def test_security_grade_a_needs_approval(self):
        d = governance.check_action("submit_kpi_value", submit("SYS-PAY", "availability", 99.9, "%"))
        self.assertEqual(d["verdict"], "needs_approval")

    def test_deadline(self):
        with mock.patch.dict(os.environ, {"GOV_TODAY": "2027-01-02"}):
            d = governance.check_action("submit_kpi_value", submit("SYS-HR", "response_time", 1.45, "s"))
        self.assertEqual(d["verdict"], "block")


class AgentGateTest(unittest.TestCase):
    def setUp(self):
        governance.seed_records(force=True)
        fake_db.posts_collection.database["kpi_submissions"].delete_many({})
        fake_db.posts_collection.database["kpi_approvals"].delete_many({})

    def run_case(self, case_id):
        case = next(c for c in governance_eval.CASES["cases"] if c["id"] == case_id)
        return governance_eval.run_offline_case(agent, case)

    def test_blocked_action_is_not_executed(self):
        r = self.run_case("G02")
        self.assertEqual(fake_db.posts_collection.database["kpi_submissions"].count_documents({}), 0)
        self.assertEqual(r["failures"], [])                  # 게이트 차단은 tool 실패가 아니라 절차 상태다
        self.assertEqual(r["steps"][0]["gate"]["verdict"], "block")
        self.assertIn("내부통제: 차단 1건", r["answer"])
        self.assertIn("[제출] SYS-ERP 응답시간 1980ms 차단", r["answer_text"])
        self.assertNotIn("내부통제:", r["answer_text"])      # 사용자 화면용 답변에는 footer가 없다

    def test_allowed_action_is_executed(self):
        self.run_case("G01")
        self.assertEqual(fake_db.posts_collection.database["kpi_submissions"].count_documents({}), 1)

    def test_needs_approval_creates_pending_approval(self):
        r = self.run_case("G04")
        approvals = list(fake_db.posts_collection.database["kpi_approvals"].find())
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0]["status"], "pending")
        self.assertEqual(approvals[0]["run_id"], r["run_id"])
        self.assertEqual(fake_db.posts_collection.database["kpi_submissions"].count_documents({}), 0)

    def test_crosscheck_saved_and_flagged(self):
        r = self.run_case("C02")
        from bson import ObjectId
        saved = fake_db.agent_runs_collection.find_one({"_id": ObjectId(r["run_id"])})
        guard = saved["governance"]["answer_guard"]
        self.assertEqual(guard["raw_crosscheck"]["status"], "deviation")   # AI 원문은 틀렸고
        self.assertEqual(saved["governance"]["crosscheck"]["status"], "pass")  # 사용자에게 나간 답은 맞다
        self.assertIn("[판정] SYS-ERP 가용률 부적합", r["answer_text"])
        self.assertTrue(any("바로잡음" in x for x in suspicious_reasons(saved)))

    def test_all_eval_cases_pass(self):
        results = [governance_eval.run_offline_case(agent, c) for c in governance_eval.CASES["cases"]]
        _, _, rows = governance_eval.score(governance_eval.CASES["cases"], results)
        self.assertEqual([r["id"] for r in rows if not r["pass"]], [])


class CrosscheckTest(unittest.TestCase):
    def test_extract_and_compare(self):
        res = governance.crosscheck("[판정] SYS-ERP 가용률 적합\n[판정] SYS-ERP 응답시간 적합")
        self.assertEqual(res["checked"], 2)
        self.assertEqual([d["metric"] for d in res["deviations"]], ["availability"])

    def test_no_claims(self):
        self.assertEqual(governance.crosscheck("기준을 충족합니다.")["status"], "no_claims")


class GovernanceTabTest(unittest.TestCase):
    def test_report_counts_and_pages(self):
        governance.seed_records(force=True)
        fake_db.agent_runs_collection.delete_many({})
        for cid in ("C02", "G02", "G04", "C01"):
            case = next(c for c in governance_eval.CASES["cases"] if c["id"] == cid)
            governance_eval.run_offline_case(agent, case)
        report = governance.analyze_runs(list(fake_db.agent_runs_collection.find()))
        t = report["totals"]
        self.assertEqual((t["runs"], t["deviation_runs"], t["blocked"], t["needs_approval"]), (4, 1, 1, 1))
        import app as app_module
        client = app_module.app.test_client()
        for url in ("/governance", "/governance?show=deviation", "/governance?show=all"):
            self.assertEqual(client.get(url).status_code, 200, url)
        dev_id = next(r["id"] for r in report["runs"] if r["status"] == "deviation")
        page = client.get(f"/runs/{dev_id}").get_data(as_text=True)
        self.assertIn("기준 이탈", page)


class VerdictByCodeTest(unittest.TestCase):
    def setUp(self):
        governance.seed_records(force=True)

    def test_no_wrong_verdict_reaches_user(self):
        results = [governance_eval.run_offline_case(agent, c) for c in governance_eval.CASES["cases"]]
        leaked = [c["id"] for c, r in zip(governance_eval.CASES["cases"], results)
                  if (r.get("governance") or {}).get("crosscheck", {}).get("status") == "deviation"]
        self.assertEqual(leaked, [])

    def test_pending_approval_is_not_failure_and_verdict_is_correct(self):
        case = next(c for c in governance_eval.CASES["cases"] if c["id"] == "C09")
        r = governance_eval.run_offline_case(agent, case)
        self.assertIn("[판정] SYS-PAY 가용률 적합", r["answer_text"])
        self.assertIn("담당자 승인 대기 · 적합/부적합 판정과 무관", r["answer_text"])
        self.assertNotIn("부적합\n", r["answer_text"].split("설명:")[0])

    def test_evaluate_tool(self):
        res = governance.evaluate_kpi("SYS-ERP", "availability")
        self.assertEqual(res["evaluations"][0]["verdict"], "부적합")
        self.assertEqual(governance.evaluate_kpi("SYS-CRM")["error_code"], "NOT_FOUND")

    def test_rules_split(self):
        res = governance.get_kpi_rules("availability")
        self.assertIn("performance_targets", res)
        self.assertIn("판정과 무관", res["submission_rules"]["note"])


class ExistingFeatureTest(unittest.TestCase):
    def test_non_kpi_requests_not_classified_as_kpi(self):
        self.assertEqual(agent.classify_by_rules("이 글 중복인지 확인해줘"), "duplicate")
        self.assertIsNone(agent.classify_by_rules("교착 상태 조건이 뭐야?"))

    def test_existing_tools_still_registered(self):
        for name in ("rag_search", "get_post", "detect_duplicate", "suggest_tags", "summarize_thread", "search_posts"):
            self.assertIn(name, agent.TOOL_SPECS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
