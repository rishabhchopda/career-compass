"""Opt-in workflow checks for a dedicated, already-migrated PostgreSQL test DB.

Set CAREERCOMPASS_TEST_DATABASE_URL to a non-production Supabase/PostgreSQL
database before running this module. It creates and removes isolated test data.
"""

import importlib
import os
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@unittest.skipUnless(os.environ.get("CAREERCOMPASS_TEST_DATABASE_URL"), "requires dedicated CAREERCOMPASS_TEST_DATABASE_URL")
class PostgresWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATABASE_BACKEND"] = "postgres"
        os.environ["DATABASE_URL"] = os.environ["CAREERCOMPASS_TEST_DATABASE_URL"]
        cls.db = importlib.reload(importlib.import_module("database"))
        cls.app_module = importlib.reload(importlib.import_module("app"))
        cls.app_module.app.config.update(TESTING=True, FLASK_SECRET_KEY="test-only-key")
        cls.token = uuid.uuid4().hex[:12]
        cls.email = f"migration-{cls.token}@example.test"
        cls.workflow_email = f"workflow-{cls.token}@example.test"
        cls.password = "MigrationTest123!"
        cls.client = cls.app_module.app.test_client()

    def test_student_registration_login_profile_and_settings(self):
        response = self.client.post("/api/register", json={
            "first_name": "Migration",
            "last_name": "Tester",
            "email": self.email,
            "password": self.password,
            "career_type": "Student",
            "job_preference": "Both",
            "skills": ["Python"],
            "target_role": "QA Engineer",
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.post("/api/register", json={
            "first_name": "Migration", "last_name": "Tester", "email": self.email,
            "password": self.password, "career_type": "Student", "job_preference": "Both",
            "skills": ["Python"], "target_role": "QA Engineer",
        }).status_code, 400)
        self.assertEqual(self.client.post("/api/login", json={"email": self.email, "password": self.password}).status_code, 200)
        self.assertEqual(self.client.get("/profile").status_code, 200)
        self.assertEqual(self.client.post("/api/settings/account", json={
            "first_name": "Migration", "last_name": "Tester", "email": self.email,
            "phone": "", "website": "", "location": "Test City",
        }).status_code, 200)

    def test_recruiter_application_tracker_and_admin_workflows(self):
        self.assertEqual(self.client.post("/api/recruiter/login", json={
            "email": "hr@technova.com", "password": "recruiter123",
        }).status_code, 200)
        self.assertIsNotNone(self.db.validate_admin("admin", "admin123"))
        admin = self.db.get_admin_by_username("admin")
        request = self.db.create_company_registration_request({
            "company_name": f"Migration Co {self.token}",
            "company_email": f"company-{self.token}@example.test",
            "company_phone": "1234567890", "company_website": "", "industry": "Technology",
            "company_size": "1-10", "company_location": "Test City", "company_description": "Test",
            "recruiter_name": "Migration Recruiter", "recruiter_designation": "HR",
            "recruiter_contact": "1234567890", "recruiter_email": f"recruiter-{self.token}@example.test",
            "login_email": f"recruiter-{self.token}@example.test", "password_hash": "test-hash",
        })
        self.assertEqual(request["result"], "created")
        reviewed = self.db.review_company_registration(request["id"], admin["id"], "Approved")
        self.assertEqual(reviewed["result"], "approved")
        recruiter_id = reviewed["recruiter_id"]
        job_id = self.db.insert_job(recruiter_id, "Migration Role", "Internship", "Remote", "", "", "Python", "Test", "Active")
        from werkzeug.security import generate_password_hash
        self.db.insert_student("Workflow", "Tester", self.workflow_email, generate_password_hash(self.password), "Student", "Both", "Python", "QA Engineer")
        student = self.db.get_student_by_email(self.workflow_email)
        application_id = self.db.create_student_application(job_id, student["id"], "Workflow Tester", self.workflow_email, "", "builder", "test.pdf")
        self.assertIsNotNone(application_id)
        for status in ("Shortlisted", "OA", "Interview", "Offer"):
            self.assertEqual(self.db.update_application_status(application_id, recruiter_id, status)["result"], "updated")
        self.assertEqual(self.db.get_application_by_id(application_id)["status"], "Offer")
        self.assertTrue(any(row["id"] == application_id for row in self.db.get_applications_for_recruiter(recruiter_id)))
        self.assertTrue(any(row["id"] == student["id"] for row in self.db.get_all_students()))
        self.assertTrue(any(row["id"] == recruiter_id for row in self.db.get_all_recruiters()))
        self.assertTrue(any(row["id"] == job_id for row in self.db.get_all_jobs()))

    @classmethod
    def tearDownClass(cls):
        conn = cls.db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM company_registration_requests WHERE company_name = ?", (f"Migration Co {cls.token}",))
        cursor.execute("DELETE FROM students WHERE email = ?", (cls.email,))
        cursor.execute("DELETE FROM students WHERE email = ?", (cls.workflow_email,))
        cursor.execute("DELETE FROM recruiters WHERE email = ?", (f"recruiter-{cls.token}@example.test",))
        conn.commit()
        conn.close()


if __name__ == "__main__":
    unittest.main()
