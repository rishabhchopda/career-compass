"""Opt-in PostgreSQL checks for recruiter deactivation and reactivation.

Set CAREERCOMPASS_RUN_RECRUITER_STATUS_TESTS=1 only for an approved live
database run. All created records carry a UUID and are removed in teardown.
"""

from __future__ import annotations

import importlib
import os
import sys
import unittest
import uuid
from pathlib import Path

from werkzeug.security import generate_password_hash


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@unittest.skipUnless(
    os.environ.get("CAREERCOMPASS_RUN_RECRUITER_STATUS_TESTS") == "1",
    "set CAREERCOMPASS_RUN_RECRUITER_STATUS_TESTS=1 for approved live status checks",
)
class RecruiterDeactivationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATABASE_BACKEND"] = "postgres"
        cls.db = importlib.reload(importlib.import_module("database"))
        cls.db.init_db()
        cls.app_module = importlib.reload(importlib.import_module("app"))
        cls.app_module.app.config.update(TESTING=True, SECRET_KEY="recruiter-status-test-only-key")

        cls.token = uuid.uuid4().hex[:12]
        cls.email = f"recruiter-status-{cls.token}@example.test"
        cls.student_email = f"recruiter-status-student-{cls.token}@example.test"
        cls.password = "RecruiterStatusTest123!"
        cls.recruiter_id = None
        cls.student_id = None
        cls.job_id = None
        cls.application_id = None
        cls.admin_client = cls.app_module.app.test_client()
        cls.recruiter_client = cls.app_module.app.test_client()

        admin = cls.db.get_admin_by_username("admin")
        if admin is None:
            raise RuntimeError("Admin account is required for recruiter status tests.")
        with cls.admin_client.session_transaction() as session:
            session["admin_id"] = admin["id"]
            session["admin_username"] = admin["username"]

        before_technova = cls.db.get_recruiter_by_email("hr@technova.com")
        if before_technova is None:
            raise RuntimeError("TechNova must exist before recruiter status tests.")
        cls.technova_before = dict(before_technova)
        conn = cls.db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM company_registration_requests WHERE company_name = 'ByteBridge Labs'")
        bytebridge = cursor.fetchone()
        conn.close()
        if bytebridge is None:
            raise RuntimeError("ByteBridge registration is required for recruiter status tests.")
        cls.bytebridge_status_before = bytebridge["status"]

    @classmethod
    def tearDownClass(cls):
        try:
            conn = cls.db.get_db_connection()
            cursor = conn.cursor()
            if cls.job_id is not None:
                cursor.execute("DELETE FROM jobs WHERE id = ?", (cls.job_id,))
            if cls.student_email:
                cursor.execute("DELETE FROM students WHERE email = ?", (cls.student_email,))
            if cls.email:
                cursor.execute("DELETE FROM recruiters WHERE email = ?", (cls.email,))
                cursor.execute("DELETE FROM company_registration_requests WHERE login_email = ?", (cls.email,))
            conn.commit()
            conn.close()
        finally:
            os.environ.pop("CAREERCOMPASS_RUN_RECRUITER_STATUS_TESTS", None)

    def test_deactivate_and_reactivate_preserves_recruiter_data(self):
        registration = self.app_module.app.test_client().post("/api/recruiter/register", json={
            "company_name": f"Recruiter Status Test {self.token}",
            "company_email": self.email,
            "company_phone": "5555555555",
            "company_website": "https://example.test",
            "industry": "Technology", "company_size": "1-10", "company_location": "Test City",
            "company_description": "Temporary recruiter status workflow test.",
            "recruiter_name": "Status Tester", "recruiter_designation": "HR",
            "recruiter_contact": "5555555555", "recruiter_email": self.email,
            "login_email": self.email, "password": self.password, "confirm_password": self.password,
        })
        self.assertEqual(registration.status_code, 201)
        request_row = self.db.get_company_registration_by_login_email(self.email)
        self.assertIsNotNone(request_row)
        self.assertEqual(
            self.admin_client.post(f"/api/admin/company-registrations/{request_row['id']}/approve", json={"remarks": "Temporary status test"}).status_code,
            200,
        )
        recruiter = self.db.get_recruiter_by_email(self.email)
        self.assertIsNotNone(recruiter)
        type(self).recruiter_id = recruiter["id"]
        recruiter_before = dict(recruiter)

        self.assertEqual(self.recruiter_client.post("/api/recruiter/login", json={"email": self.email, "password": self.password}).status_code, 200)
        type(self).job_id = self.db.insert_job(
            self.recruiter_id, "Temporary Status Test Role", "Internship", "Remote", "", "", "Python", "Temporary test job", "Active"
        )
        self.db.insert_student(
            "Status", "Student", self.student_email, generate_password_hash(self.password), "Student", "Both", "Python", "QA Engineer"
        )
        student = self.db.get_student_by_email(self.student_email)
        type(self).student_id = student["id"]
        type(self).application_id = self.db.create_student_application(
            self.job_id, self.student_id, "Status Student", self.student_email, "", "builder", ""
        )
        self.assertIsNotNone(self.application_id)
        conn = self.db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS count FROM application_status_history WHERE application_id = ?", (self.application_id,))
        history_count_before = cursor.fetchone()["count"]
        conn.close()

        deactivated = self.admin_client.post(f"/api/admin/recruiters/{self.recruiter_id}/delete")
        self.assertEqual(deactivated.status_code, 200)
        recruiter_after_deactivate = self.db.get_recruiter_by_email(self.email)
        self.assertIsNotNone(recruiter_after_deactivate)
        self.assertEqual(recruiter_after_deactivate["id"], recruiter_before["id"])
        self.assertEqual(recruiter_after_deactivate["password_hash"], recruiter_before["password_hash"])
        self.assertEqual(recruiter_after_deactivate["account_status"], "Inactive")
        self.assertIsNotNone(self.db.get_job_by_id(self.job_id, self.recruiter_id))
        self.assertIsNotNone(self.db.get_application_by_id(self.application_id))
        conn = self.db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) AS count FROM application_status_history WHERE application_id = ?", (self.application_id,))
        self.assertEqual(cursor.fetchone()["count"], history_count_before)
        conn.close()

        inactive_login = self.app_module.app.test_client().post("/api/recruiter/login", json={"email": self.email, "password": self.password})
        self.assertEqual(inactive_login.status_code, 403)
        self.assertIn("inactive", inactive_login.get_json()["errors"]["email"].lower())
        admin_page = self.admin_client.get("/admin/recruiters")
        self.assertEqual(admin_page.status_code, 200)
        admin_page_content = admin_page.get_data(as_text=True)
        self.assertIn(f"Recruiter Status Test {self.token}", admin_page_content)
        self.assertIn("Inactive", admin_page_content)
        self.assertIn("Reactivate", admin_page_content)

        duplicate = self.app_module.app.test_client().post("/api/recruiter/register", json={
            "company_name": f"Duplicate Status Test {self.token}",
            "company_email": self.email,
            "company_phone": "5555555555",
            "company_website": "https://example.test",
            "industry": "Technology", "company_size": "1-10", "company_location": "Test City",
            "company_description": "Duplicate attempt.",
            "recruiter_name": "Duplicate Tester", "recruiter_designation": "HR",
            "recruiter_contact": "5555555555", "recruiter_email": self.email,
            "login_email": self.email, "password": self.password, "confirm_password": self.password,
        })
        self.assertEqual(duplicate.status_code, 409)

        reactivated = self.admin_client.post(f"/api/admin/recruiters/{self.recruiter_id}/reactivate")
        self.assertEqual(reactivated.status_code, 200)
        recruiter_after_reactivate = self.db.get_recruiter_by_email(self.email)
        self.assertEqual(recruiter_after_reactivate["id"], recruiter_before["id"])
        self.assertEqual(recruiter_after_reactivate["password_hash"], recruiter_before["password_hash"])
        self.assertEqual(recruiter_after_reactivate["account_status"], "Active")
        self.assertEqual(self.recruiter_client.post("/api/recruiter/login", json={"email": self.email, "password": self.password}).status_code, 200)
        reactivated_admin_page = self.admin_client.get("/admin/recruiters").get_data(as_text=True)
        self.assertIn("Deactivate", reactivated_admin_page)
        self.assertEqual(self.db.get_company_registration_by_login_email(self.email)["status"], "Approved")
        self.assertEqual(dict(self.db.get_recruiter_by_email("hr@technova.com")), self.technova_before)
        conn = self.db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM company_registration_requests WHERE company_name = 'ByteBridge Labs'")
        self.assertEqual(cursor.fetchone()["status"], self.bytebridge_status_before)
        cursor.execute("SELECT COUNT(*) AS count FROM recruiters WHERE company_name = 'ByteBridge Labs'")
        self.assertEqual(cursor.fetchone()["count"], 0)
        conn.close()


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
