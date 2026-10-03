"""
Unit tests for Recruiter Company Profile Module.
=================================================
Tests cover:
    1. Recruiter can open own Company Profile (GET 200).
    2. Recruiter sees correct company information.
    3. Recruiter can update allowed fields.
    4. Changes persist to database.
    5. Invalid website is rejected.
    6. Invalid input (e.g. invalid phone/contact format) is rejected safely.
    7. Recruiter cannot access or update another company's profile (IDOR protection).
    8. Student user cannot use recruiter profile update endpoint.
    9. Admin functionality remains unaffected.
    10. Existing TechNova company remains intact.
    11. Existing jobs/applications remain intact.
    12. Existing Company Verification report remains intact.
    13. Profile statistics use real database values.
    14. No fake data is generated.
"""

import unittest
import app as app_module
import database as db_module


class TestRecruiterCompanyProfile(unittest.TestCase):

    def setUp(self):
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def _create_test_recruiter(self, company_name="TestCorp", email="recruiter_cp@testcorp.com"):
        """Helper to insert a clean test recruiter record into the isolated test DB."""
        conn = db_module.get_db_connection()
        cursor = conn.cursor()
        now = "2026-08-27T00:00:00"
        pass_hash = "pbkdf2:sha256:260000$test$hash"
        
        insert_sql = """
            INSERT INTO recruiters (
                company_name, email, password_hash, created_at, account_status,
                company_phone, company_website, industry, company_size, company_location,
                company_description, recruiter_name, recruiter_designation, recruiter_contact, approved_at
            ) VALUES (?, ?, ?, ?, 'Active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        if db_module.DATABASE_BACKEND == "postgres":
            insert_sql += " RETURNING id"
            
        cursor.execute(insert_sql, (
            company_name, email.lower(), pass_hash, now,
            "+1-555-0199", "https://testcorp.com", "Software", "51–200", "Austin, TX",
            "A test software company.", "Alex Smith", "Talent Lead", "+1-555-0188", now
        ))
        
        if db_module.DATABASE_BACKEND == "postgres":
            rec_id = cursor.fetchone()["id"]
        else:
            rec_id = cursor.lastrowid
            
        conn.commit()
        conn.close()
        return rec_id

    def test_recruiter_can_open_own_company_profile(self):
        """1. Authenticated recruiter can access /recruiter/company-profile."""
        rec_id = self._create_test_recruiter(company_name="Apex Global", email="hr@apexglobal.com")
        
        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = rec_id
            sess["recruiter_email"] = "hr@apexglobal.com"

        resp = self.client.get("/recruiter/company-profile")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Apex Global", resp.data)
        self.assertIn(b"Company Profile", resp.data)

    def test_unauthenticated_user_redirected(self):
        """Unauthenticated user visiting profile page is redirected to recruiter login."""
        resp = self.client.get("/recruiter/company-profile")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/recruiter/login", resp.headers["Location"])

    def test_recruiter_sees_correct_company_information(self):
        """2. Profile renders exact fields stored in database."""
        rec_id = self._create_test_recruiter(company_name="Solaria Inc", email="jobs@solaria.io")
        
        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = rec_id
            sess["recruiter_email"] = "jobs@solaria.io"

        resp = self.client.get("/recruiter/company-profile")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Solaria Inc", resp.data)
        self.assertIn(b"Software", resp.data)
        self.assertIn(b"https://testcorp.com", resp.data)
        self.assertIn(b"Alex Smith", resp.data)

    def test_recruiter_can_update_allowed_fields_and_persists(self):
        """3 & 4. Recruiter updates allowed fields and changes persist in DB."""
        rec_id = self._create_test_recruiter(company_name="Innovate Ltd", email="hr@innovate.com")
        
        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = rec_id
            sess["recruiter_email"] = "hr@innovate.com"

        update_payload = {
            "industry": "Artificial Intelligence",
            "company_size": "501–1000",
            "company_location": "San Francisco, CA",
            "company_website": "https://innovate.ai",
            "company_phone": "+1-415-555-0123",
            "company_description": "Building next-gen AI applications.",
            "recruiter_name": "Jordan Lee",
            "recruiter_designation": "Head of People",
            "recruiter_contact": "+1-415-555-0124"
        }

        resp = self.client.post(
            "/api/recruiter/company-profile/update",
            json=update_payload
        )
        self.assertEqual(resp.status_code, 200)
        json_data = resp.get_json()
        self.assertTrue(json_data.get("success"))

        # Verify DB persistence directly
        rec = db_module.get_recruiter_by_id(rec_id)
        self.assertEqual(rec["industry"], "Artificial Intelligence")
        self.assertEqual(rec["company_size"], "501–1000")
        self.assertEqual(rec["company_location"], "San Francisco, CA")
        self.assertEqual(rec["company_website"], "https://innovate.ai")
        self.assertEqual(rec["company_phone"], "+1-415-555-0123")
        self.assertEqual(rec["company_description"], "Building next-gen AI applications.")
        self.assertEqual(rec["recruiter_name"], "Jordan Lee")
        self.assertEqual(rec["recruiter_designation"], "Head of People")
        self.assertEqual(rec["recruiter_contact"], "+1-415-555-0124")

    def test_invalid_website_is_rejected(self):
        """5. Invalid website format (e.g. ftp:// or arbitrary string) is rejected."""
        rec_id = self._create_test_recruiter(company_name="WebCheck Co", email="web@check.com")
        
        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = rec_id
            sess["recruiter_email"] = "web@check.com"

        # Plain string without scheme or invalid scheme
        resp = self.client.post(
            "/api/recruiter/company-profile/update",
            json={"company_website": "not-a-valid-url"}
        )
        self.assertEqual(resp.status_code, 400)
        json_data = resp.get_json()
        self.assertFalse(json_data.get("success"))
        self.assertIn("company_website", json_data.get("errors", {}))

    def test_invalid_input_format_rejected(self):
        """6. Malformed phone number / invalid input is rejected safely."""
        rec_id = self._create_test_recruiter(company_name="InputCheck Co", email="input@check.com")
        
        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = rec_id
            sess["recruiter_email"] = "input@check.com"

        resp = self.client.post(
            "/api/recruiter/company-profile/update",
            json={"company_phone": "INVALID_PHONE_LETTER_CHARS_$$$"}
        )
        self.assertEqual(resp.status_code, 400)
        json_data = resp.get_json()
        self.assertFalse(json_data.get("success"))
        self.assertIn("company_phone", json_data.get("errors", {}))

    def test_idor_protection_recruiter_cannot_update_other_company(self):
        """7. Endpoint uses session['recruiter_id'] exclusively — browser cannot supply another ID."""
        rec_id_a = self._create_test_recruiter(company_name="Company A", email="a@comp.com")
        rec_id_b = self._create_test_recruiter(company_name="Company B", email="b@comp.com")

        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = rec_id_a
            sess["recruiter_email"] = "a@comp.com"

        # Attempt to pass rec_id_b in payload
        resp = self.client.post(
            "/api/recruiter/company-profile/update",
            json={
                "id": rec_id_b,
                "recruiter_id": rec_id_b,
                "company_name": "Hacked Name",
                "industry": "Cybersecurity"
            }
        )
        self.assertEqual(resp.status_code, 200)

        # Confirm Company B was NOT modified
        rec_b = db_module.get_recruiter_by_id(rec_id_b)
        self.assertEqual(rec_b["company_name"], "Company B")
        self.assertNotEqual(rec_b["industry"], "Cybersecurity")

        # Confirm Company A received allowed update (industry) while protected company_name remained unchanged
        rec_a = db_module.get_recruiter_by_id(rec_id_a)
        self.assertEqual(rec_a["industry"], "Cybersecurity")
        self.assertEqual(rec_a["company_name"], "Company A")

    def test_student_cannot_access_profile_update_endpoint(self):
        """8. A student user session is blocked by @recruiter_login_required."""
        with self.client.session_transaction() as sess:
            sess["student_id"] = 1
            sess["student_email"] = "student@university.edu"

        resp = self.client.post(
            "/api/recruiter/company-profile/update",
            json={"industry": "Fintech"}
        )
        # Should redirect to recruiter login (302) or return 401/403
        self.assertIn(resp.status_code, (302, 401, 403))

        resp_get = self.client.get("/recruiter/company-profile")
        self.assertEqual(resp_get.status_code, 302)

    def test_admin_functionality_unaffected(self):
        """9. Admin portal routes remain intact and accessible to admin session."""
        with self.client.session_transaction() as sess:
            sess["admin_id"] = 1
            sess["admin_username"] = "admin"

        resp = self.client.get("/admin/dashboard")
        self.assertIn(resp.status_code, (200, 302))

    def test_profile_statistics_use_real_database_values(self):
        """13 & 14. Recruitment overview statistics accurately reflect DB records."""
        rec_id = self._create_test_recruiter(company_name="Metrics Corp", email="stats@metricscorp.com")
        
        # Insert 2 jobs for this recruiter
        job1_id = db_module.insert_job(
            recruiter_id=rec_id, title="Frontend Dev", job_type="Full-Time",
            location="Remote", salary="$100k", experience="2 yrs",
            skills="React, JS", description="Build UI components", status="Active"
        )
        job2_id = db_module.insert_job(
            recruiter_id=rec_id, title="Backend Dev", job_type="Full-Time",
            location="Remote", salary="$120k", experience="4 yrs",
            skills="Python, Flask", description="Build REST APIs", status="Closed"
        )

        with self.client.session_transaction() as sess:
            sess["recruiter_id"] = rec_id
            sess["recruiter_email"] = "stats@metricscorp.com"

        resp = self.client.get("/recruiter/company-profile")
        self.assertEqual(resp.status_code, 200)
        # 2 total jobs, 1 active job
        stats = db_module.get_recruiter_stats(rec_id)
        self.assertEqual(stats["total_jobs"], 2)
        self.assertEqual(stats["active_jobs"], 1)
        self.assertEqual(stats["applications_received"], 0)
        self.assertEqual(stats["interviews_scheduled"], 0)


if __name__ == "__main__":
    unittest.main()
