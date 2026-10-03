"""
Unit tests for AI Company Verification & Trust Analysis Module.
================================================================
Tests cover:
    1. Authorization & Role Isolation (Admin only access, Recruiter/Student blocked)
    2. Deterministic Trust Scoring (Clamped 0-100, no fabricated figures)
    3. Gemini LLM Integration & Fallback Handling (Missing key, invalid JSON)
    4. Evidence Collection & Direct Source URLs
    5. Caching vs Refresh Research Behavior
    6. Performance & Hiring Signal Distinctions
    7. Existing Recruiter Approval Workflow Integrity
"""

import json
import os
import unittest
from unittest.mock import patch, MagicMock

import app as app_module
import database as db_module
import company_verification as cv_module


def _get_or_create_test_admin_id():
    """Helper to ensure at least one admin exists in the test DB and return their ID."""
    conn = db_module.get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM admins LIMIT 1")
    row = cursor.fetchone()
    if row:
        admin_id = row["id"]
        conn.close()
        return admin_id
    
    # Create test admin
    import werkzeug.security
    pass_hash = werkzeug.security.generate_password_hash("admin123")
    now = "2026-08-27T00:00:00"
    if db_module.DATABASE_BACKEND == "postgres":
        cursor.execute(
            "INSERT INTO admins (username, password_hash, created_at) VALUES (%s, %s, %s) RETURNING id",
            ("testadmin_vc", pass_hash, now)
        )
        admin_id = cursor.fetchone()["id"]
    else:
        cursor.execute(
            "INSERT INTO admins (username, password_hash, created_at) VALUES (?, ?, ?)",
            ("testadmin_vc", pass_hash, now)
        )
        admin_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return admin_id


class TestCompanyVerificationAuth(unittest.TestCase):
    """Verifies RBAC and security isolation for company verification endpoints."""

    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def test_unauthorized_user_cannot_access_verification(self):
        """Unauthenticated requests to verification endpoints must be blocked/redirected."""
        response = self.client.get("/api/admin/company-registrations/1/verification")
        self.assertIn(response.status_code, (302, 401))

        response = self.client.post("/api/admin/company-registrations/1/research")
        self.assertIn(response.status_code, (302, 401))

    def test_recruiter_cannot_access_or_modify_verification(self):
        """A recruiter session cannot access admin verification APIs."""
        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = 10
            sess["recruiter_email"] = "recruiter@techcorp.com"

        response = self.client.get("/api/admin/company-registrations/1/verification")
        self.assertIn(response.status_code, (302, 401, 403))

        response = self.client.post(
            "/api/admin/company-registrations/1/research",
            json={"refresh": True}
        )
        self.assertIn(response.status_code, (302, 401, 403))

    def test_student_cannot_access_admin_verification(self):
        """A student session cannot access admin verification APIs."""
        with self.client.session_transaction() as sess:
            sess["student_id"] = 5

        response = self.client.get("/api/admin/company-registrations/1/verification")
        self.assertIn(response.status_code, (302, 401, 403))


class TestDeterministicTrustScoring(unittest.TestCase):
    """Tests the deterministic trust scoring engine calculations."""

    def test_score_is_always_clamped_between_0_and_100(self):
        """Scores must strictly remain within range [0, 100]."""
        sample_company = {
            "company_name": "Acme Innovations",
            "company_email": "contact@acme.com",
            "company_phone": "1234567890",
            "company_website": "https://acme.com",
            "industry": "Software",
            "company_size": "50-200",
            "company_location": "San Francisco, CA",
            "company_description": "Established tech company founded in 2012.",
            "recruiter_name": "Alice Smith",
            "recruiter_designation": "HR Director",
            "recruiter_contact": "9876543210"
        }
        evidence = cv_module.fetch_public_web_evidence(sample_company)
        overall_score, params, warnings, perf, hiring = cv_module.calculate_deterministic_trust_score(
            sample_company, evidence, careercompass_job_count=3
        )
        self.assertGreaterEqual(overall_score, 0)
        self.assertLessEqual(overall_score, 100)
        self.assertIsInstance(overall_score, int)

    def test_missing_data_does_not_fabricate_financials(self):
        """
        Missing 5-year performance data must not fabricate financial figures.
        The result must be a structured dict with has_data=False and an
        'Insufficient' note instead of any invented revenue/profit values.
        """
        sample_company = {
            "company_name": "New Venture Labs",
            "company_email": "info@newventure.io",
            "company_website": "https://newventure.io",
            "company_location": "Austin, TX",
            "industry": "AI"
        }
        evidence = cv_module.fetch_public_web_evidence(sample_company)
        overall_score, params, warnings, perf, hiring = cv_module.calculate_deterministic_trust_score(
            sample_company, evidence
        )
        # Must be a structured dict, not a plain string
        self.assertIsInstance(perf, dict, "five_year_performance must be a structured dict")
        # Must explicitly mark no fabricated data
        self.assertFalse(perf.get("has_data", True), "has_data must be False when no financial info was found")
        self.assertEqual(perf.get("years"), [], "years list must be empty when no data found")
        # Note must contain 'Insufficient' — no fabricated figures
        self.assertIn("Insufficient", perf.get("note", ""), "note must state 'Insufficient'")
        self.assertEqual(perf.get("overall_trend"), "Insufficient Data")

    def test_hiring_patterns_distinguish_careercompass_from_public(self):
        """Hiring patterns must clearly separate internal CareerCompass job history from public signals."""
        sample_company = {"company_name": "ByteBridge Labs"}
        evidence = []
        overall, params, warnings, perf, hiring = cv_module.calculate_deterministic_trust_score(
            sample_company, evidence, careercompass_job_count=5
        )
        self.assertIn("careercompass_hiring_history", hiring)
        self.assertIn("public_hiring_signals", hiring)
        self.assertIn("5 jobs posted on CareerCompass", hiring["careercompass_hiring_history"])

    def test_trust_level_mapping(self):
        """Test mapping from numeric scores to trust levels."""
        self.assertEqual(cv_module.get_trust_level(90), "Highly Trusted")
        self.assertEqual(cv_module.get_trust_level(75), "Trusted")
        self.assertEqual(cv_module.get_trust_level(60), "Moderate — Review Carefully")
        self.assertEqual(cv_module.get_trust_level(40), "Low Trust")
        self.assertEqual(cv_module.get_trust_level(15), "High Risk")


class TestGeminiIntegrationAndFallback(unittest.TestCase):
    """Tests Gemini LLM API handling, fallback, and key management."""

    def test_missing_api_key_handled_gracefully(self):
        """When GEMINI_API_KEY is missing, system must proceed with deterministic fallback without error."""
        with patch.dict(os.environ, {}, clear=True):
            res = cv_module._call_gemini_api("test prompt")
            self.assertIsNone(res)

    def test_invalid_gemini_response_handled_safely(self):
        """If Gemini returns invalid JSON, system must handle gracefully without crashing."""
        import uuid
        token = uuid.uuid4().hex[:6]
        req_res = db_module.create_company_registration_request({
            "company_name": f"Fallback Tech {token}",
            "company_email": f"contact_{token}@fallbacktech.com",
            "company_phone": "555-0199",
            "company_website": "https://fallbacktech.com",
            "industry": "IT",
            "company_size": "10-50",
            "company_location": "Seattle, WA",
            "company_description": "Software development studio.",
            "recruiter_name": "Bob Jones",
            "recruiter_designation": "Manager",
            "recruiter_contact": "555-0188",
            "recruiter_email": f"bob_{token}@fallbacktech.com",
            "login_email": f"bob_{token}@fallbacktech.com",
            "password_hash": "hash"
        })
        req_id = req_res["id"]
        sample_req = db_module.get_company_registration_request(req_id)

        with patch("company_verification._call_gemini_api", return_value=None):
            report = cv_module.verify_company(dict(sample_req), force_refresh=True)
            self.assertIsNotNone(report)
            self.assertEqual(report["status"], "Completed")
            self.assertEqual(report["model_name"], "rule_engine_fallback")
            # Clean up
            db_module.delete_company_verification_report(req_id)


class TestEvidenceAndCaching(unittest.TestCase):
    """Tests evidence storing, source links, and caching behavior."""

    def test_evidence_source_urls_are_stored(self):
        """Evidence items must store valid source URLs."""
        sample_company = {
            "company_name": "CloudScale Inc",
            "company_website": "https://cloudscale.io",
            "company_email": "recruiter@cloudscale.io",
            "company_location": "Chicago, IL",
            "industry": "Cloud"
        }
        evidence = cv_module.fetch_public_web_evidence(sample_company)
        self.assertTrue(any("cloudscale.io" in e["source_url"] for e in evidence if e.get("source_url")))

    def test_cached_report_reused_unless_refresh_requested(self):
        """Subsequent verification calls must return cached report from DB unless force_refresh=True."""
        import uuid
        token = uuid.uuid4().hex[:6]
        req_res = db_module.create_company_registration_request({
            "company_name": f"CacheTest Software {token}",
            "company_email": f"hr_{token}@cachetest.com",
            "company_phone": "123",
            "company_website": "https://cachetest.com",
            "industry": "Software",
            "company_size": "1-10",
            "company_location": "Remote",
            "company_description": "Remote tech corp",
            "recruiter_name": "Sam",
            "recruiter_designation": "Lead",
            "recruiter_contact": "123",
            "recruiter_email": f"sam_{token}@cachetest.com",
            "login_email": f"sam_{token}@cachetest.com",
            "password_hash": "hash"
        })

        req_id = req_res["id"]
        sample_req = db_module.get_company_registration_request(req_id)

        # First run generates and caches report
        report1 = cv_module.verify_company(dict(sample_req), force_refresh=True)

        with patch("company_verification.fetch_public_web_evidence") as mock_fetch:
            # Second run with force_refresh=False should NOT call fetch_public_web_evidence
            report2 = cv_module.verify_company(dict(sample_req), force_refresh=False)
            mock_fetch.assert_not_called()
            self.assertEqual(report1["id"], report2["id"])

        # Clean up test DB entry
        db_module.delete_company_verification_report(req_id)


class TestPerformanceAndHiringRendering(unittest.TestCase):
    """
    Tests the structured five-year performance and hiring trend data that feeds
    the template's rendered sections.  No fabricated financial figures or fake URLs.
    """

    def _make_company(self, token=None):
        """Returns a minimal company dict suitable for scoring and verify_company."""
        if token is None:
            import uuid
            token = uuid.uuid4().hex[:6]
        return {
            "company_name": f"PerfTest Corp {token}",
            "company_email": f"hr_{token}@perftest.io",
            "company_phone": "555-0100",
            "company_website": f"https://perftest{token}.io",
            "industry": "Technology",
            "company_size": "50-200",
            "company_location": "London, UK",
            "company_description": "Cloud software company.",
            "recruiter_name": "Jane Smith",
            "recruiter_designation": "HR Manager",
            "recruiter_contact": "555-0199",
            "recruiter_email": f"jane_{token}@perftest.io",
            "login_email": f"jane_{token}@perftest.io",
            "password_hash": "hash"
        }

    # ───────────────────────────────────────────────────────────────────────────────
    # Five-Year Performance tests
    # ───────────────────────────────────────────────────────────────────────────────

    def test_five_year_performance_is_structured_dict(self):
        """five_year_performance must be a dict (not a plain string) with required keys."""
        evidence = []
        _, _, _, perf, _ = cv_module.calculate_deterministic_trust_score(
            {"company_name": "StructTest Co"}, evidence
        )
        self.assertIsInstance(perf, dict, "five_year_performance must be a dict")
        for key in ("years", "overall_trend", "has_data", "note", "data_range"):
            self.assertIn(key, perf, f"Missing required key '{key}' in five_year_performance")

    def test_insufficient_performance_has_data_false(self):
        """When no financial records exist, has_data must be False and years must be empty."""
        _, _, _, perf, _ = cv_module.calculate_deterministic_trust_score(
            {"company_name": "Minimal Co"}, []
        )
        self.assertFalse(perf["has_data"])
        self.assertEqual(perf["years"], [])
        self.assertIn("Insufficient", perf["note"])

    def test_performance_data_range_covers_five_years(self):
        """data_range must be present and formatted as a year span."""
        from datetime import datetime
        current_year = datetime.now().year
        _, _, _, perf, _ = cv_module.calculate_deterministic_trust_score(
            {"company_name": "Range Check Inc"}, []
        )
        self.assertIn(str(current_year), perf["data_range"])
        self.assertIn(str(current_year - 4), perf["data_range"])

    def test_performance_overall_trend_defaults_to_insufficient(self):
        """When no data is available, overall_trend must be 'Insufficient Data'."""
        _, _, _, perf, _ = cv_module.calculate_deterministic_trust_score(
            {"company_name": "Trend Check Corp"}, []
        )
        self.assertEqual(perf["overall_trend"], "Insufficient Data")

    # ───────────────────────────────────────────────────────────────────────────────
    # Hiring Trend tests
    # ───────────────────────────────────────────────────────────────────────────────

    def test_hiring_patterns_has_all_required_fields(self):
        """hiring_patterns must contain all structured fields for the template."""
        _, _, _, _, hiring = cv_module.calculate_deterministic_trust_score(
            {"company_name": "HireTest LLC"}, [], careercompass_job_count=2
        )
        required_keys = [
            "careercompass_jobs_count",
            "careercompass_hiring_history",
            "careercompass_years",
            "public_hiring_signals",
            "public_trend",
            "public_years",
            "entry_level_hiring",
            "experienced_hiring",
            "internship_hiring",
            "current_openings",
        ]
        for key in required_keys:
            self.assertIn(key, hiring, f"Missing required field '{key}' in hiring_patterns")

    def test_careercompass_jobs_count_is_numeric(self):
        """careercompass_jobs_count must be an integer equal to the passed-in count."""
        _, _, _, _, hiring = cv_module.calculate_deterministic_trust_score(
            {"company_name": "CountTest Inc"}, [], careercompass_job_count=7
        )
        self.assertIsInstance(hiring["careercompass_jobs_count"], int)
        self.assertEqual(hiring["careercompass_jobs_count"], 7)

    def test_insufficient_hiring_details_default_to_string(self):
        """entry_level_hiring, experienced_hiring, internship_hiring default to 'Insufficient public data'."""
        _, _, _, _, hiring = cv_module.calculate_deterministic_trust_score(
            {"company_name": "Default Hiring Co"}, []
        )
        self.assertEqual(hiring["entry_level_hiring"], "Insufficient public data")
        self.assertEqual(hiring["experienced_hiring"], "Insufficient public data")
        self.assertEqual(hiring["internship_hiring"], "Insufficient public data")
        self.assertEqual(hiring["public_trend"], "Insufficient Data")

    def test_hiring_trend_evidence_links_available_in_full_report(self):
        """
        After a full verify_company() run, the report must contain evidence items
        that have source_url set, satisfying the 'Open Evidence' link requirement.
        At least the website or public existence evidence must carry a URL.
        """
        import uuid
        token = uuid.uuid4().hex[:6]
        req_res = db_module.create_company_registration_request(self._make_company(token))
        req_id = req_res["id"]
        sample_req = db_module.get_company_registration_request(req_id)

        with patch("company_verification._call_gemini_api", return_value=None):
            report = cv_module.verify_company(dict(sample_req), force_refresh=True)

        # At least one evidence item must have a source_url
        evidence_with_urls = [e for e in report.get("evidence", []) if e.get("source_url")]
        self.assertTrue(
            len(evidence_with_urls) > 0,
            "At least one evidence item must carry a source_url for 'Open Evidence' links"
        )

        # Cleanup
        db_module.delete_company_verification_report(req_id)


class TestExistingWorkflowNonRegression(unittest.TestCase):
    """Ensures existing recruiter approval, job match, skill gap, and resume features are completely unaffected."""

    def test_existing_recruiter_approval_flow_unaffected(self):
        """Admin can still approve pending company registration requests normally."""
        admin_id = _get_or_create_test_admin_id()
        import uuid
        token = uuid.uuid4().hex[:6]
        dummy_details = {
            "company_name": f"NonRegression Corp {token}",
            "company_email": f"admin_{token}@nonreg.com",
            "company_phone": "123456",
            "company_website": "https://nonreg.com",
            "industry": "Finance",
            "company_size": "50-100",
            "company_location": "New York, NY",
            "company_description": "Financial analytics company.",
            "recruiter_name": "Sarah Connor",
            "recruiter_designation": "Talent Acquisition",
            "recruiter_contact": "987654",
            "recruiter_email": f"sarah_{token}@nonreg.com",
            "login_email": f"sarah_{token}@nonreg.com",
            "password_hash": "hashed_pass"
        }

        res = db_module.create_company_registration_request(dummy_details)
        self.assertEqual(res["result"], "created")
        req_id = res["id"]

        # Admin approves
        appres = db_module.review_company_registration(req_id, admin_id=admin_id, decision="Approved", remarks="Approved after review.")
        self.assertEqual(appres["result"], "approved")

        # Verify status in database
        updated = db_module.get_company_registration_request(req_id)
        self.assertEqual(updated["status"], "Approved")


if __name__ == "__main__":
    unittest.main()
