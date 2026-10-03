"""Opt-in, end-to-end PostgreSQL cutover checks using temporary Flask data.

Set CAREERCOMPASS_RUN_CUTOVER_TESTS=1 only after the production migration has
been approved. The suite creates records whose emails/names contain a UUID and
removes only those records during cleanup.
"""

from __future__ import annotations

import importlib
import os
import sys
import unittest
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@unittest.skipUnless(
    os.environ.get("CAREERCOMPASS_RUN_CUTOVER_TESTS") == "1",
    "set CAREERCOMPASS_RUN_CUTOVER_TESTS=1 for approved live cutover checks",
)
class PostgresCutoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATABASE_BACKEND"] = "postgres"
        cls.db = importlib.reload(importlib.import_module("database"))
        cls.db.init_db()
        cls.app_module = importlib.reload(importlib.import_module("app"))
        cls.app_module.app.config.update(TESTING=True, SECRET_KEY="cutover-test-only-key")

        cls.token = uuid.uuid4().hex[:12]
        cls.student_email = f"migration-test-student-{cls.token}@example.test"
        cls.student_password = "CutoverTest123!"
        cls.rejected_company_email = f"migration-test-rejected-{cls.token}@example.test"
        cls.approved_company_email = f"migration-test-approved-{cls.token}@example.test"
        cls.application_id = None
        cls.resume_filename = None
        cls.student_id = None
        cls.student_client = cls.app_module.app.test_client()
        cls.recruiter_client = cls.app_module.app.test_client()
        cls.admin_client = cls.app_module.app.test_client()

        existing_ids = [row["id"] for row in cls.db.get_all_students()]
        cls.preexisting_student_id = max(existing_ids, default=0)
        response = cls.student_client.post("/api/register", json={
            "first_name": "Migration",
            "last_name": "TestStudent",
            "email": cls.student_email,
            "password": cls.student_password,
            "career_type": "Student",
            "job_preference": "Both",
            "skills": ["Python", "PostgreSQL"],
            "target_role": "QA Engineer",
        })
        if response.status_code != 201:
            raise RuntimeError("Could not create the approved temporary cutover student.")
        student = cls.db.get_student_by_email(cls.student_email)
        if student is None:
            raise RuntimeError("Temporary student was not persisted through PostgreSQL.")
        cls.student_id = student["id"]
        jobs = cls.db.get_all_jobs()
        if not jobs:
            raise RuntimeError("The migrated database has no job available for the cutover test.")
        cls.job_id = jobs[0]["id"]

    @classmethod
    def tearDownClass(cls):
        # The app's admin route exercises this path during the test; direct calls
        # here are only a failure-safe cleanup fallback for UUID-tagged records.
        try:
            for company_email in (cls.rejected_company_email, cls.approved_company_email):
                conn = cls.db.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("DELETE FROM recruiters WHERE email = ?", (company_email,))
                cursor.execute(
                    "DELETE FROM company_registration_requests WHERE login_email = ?",
                    (company_email,),
                )
                conn.commit()
                conn.close()
            if cls.student_id is not None:
                cls.db.admin_delete_student(cls.student_id)
            if cls.resume_filename:
                resume_dir = Path(cls.app_module.RESUME_UPLOAD_DIR).resolve()
                candidate = (resume_dir / cls.resume_filename).resolve()
                if candidate.parent == resume_dir and candidate.name.startswith(f"application-{cls.student_id}-"):
                    candidate.unlink(missing_ok=True)
        finally:
            os.environ.pop("CAREERCOMPASS_RUN_CUTOVER_TESTS", None)

    def _student_login(self):
        response = self.student_client.post("/api/login", json={
            "email": self.student_email,
            "password": self.student_password,
        })
        self.assertEqual(response.status_code, 200)

    def test_public_pages_and_migrated_records(self):
        for path in ("/", "/login", "/recruiter/login", "/admin/login"):
            self.assertEqual(self.app_module.app.test_client().get(path).status_code, 200)
        self.assertEqual(self.db.DATABASE_BACKEND, "postgres")
        self.assertIsNotNone(self.db.get_admin_by_username("admin"))
        recruiter = self.db.get_recruiter_by_email("hr@technova.com")
        self.assertIsNotNone(recruiter)
        self.assertEqual(recruiter["company_name"], "TechNova Solutions")
        self.assertGreaterEqual(len(self.db.get_all_jobs()), 1)
        self.assertGreaterEqual(len(self.db.get_all_applications()), 1)

    def test_student_recruiter_admin_and_company_workflows(self):
        self.assertGreater(self.student_id, self.preexisting_student_id)
        self._student_login()
        for path in ("/dashboard", "/profile", "/settings", "/notifications", "/saved-jobs", "/resume-builder", "/applications"):
            self.assertEqual(self.student_client.get(path).status_code, 200)

        self.assertEqual(self.student_client.post("/api/settings/account", json={
            "first_name": "Migration", "last_name": "TestStudent",
            "email": self.student_email, "phone": "", "website": "", "location": "Test City",
        }).status_code, 200)
        self.assertEqual(self.student_client.get("/api/jobs").status_code, 200)
        self.assertEqual(self.student_client.post(f"/api/jobs/{self.job_id}/save").status_code, 200)
        self.assertIn(self.job_id, self.student_client.get("/api/jobs/saved-ids").get_json()["saved_ids"])
        self.assertEqual(self.student_client.get("/api/notifications").status_code, 200)

        self.assertEqual(self.student_client.post("/api/resume/save", json={
            "template": "classic",
            "resume": {"personal": {"name": "Migration TestStudent", "email": self.student_email}, "skills": ["Python"]},
        }).status_code, 200)
        self.assertEqual(self.student_client.get("/api/resume").status_code, 200)
        applied = self.student_client.post(f"/api/jobs/{self.job_id}/apply")
        self.assertEqual(applied.status_code, 201)
        type(self).application_id = applied.get_json()["application_id"]
        application = self.db.get_application_by_id(self.application_id)
        self.assertEqual(application["student_id"], self.student_id)
        self.assertEqual(application["job_id"], self.job_id)
        type(self).resume_filename = application["resume_file_path"]

        self.assertEqual(self.recruiter_client.post("/api/recruiter/login", json={
            "email": "hr@technova.com", "password": "recruiter123",
        }).status_code, 200)
        self.assertEqual(self.recruiter_client.get("/recruiter/dashboard").status_code, 200)
        self.assertEqual(self.recruiter_client.get("/recruiter/manage-jobs").status_code, 200)
        self.assertEqual(self.recruiter_client.get("/recruiter/applicants").status_code, 200)
        self.assertEqual(self.recruiter_client.get(f"/api/recruiter/jobs/{self.job_id}").status_code, 200)
        self.assertEqual(
            self.recruiter_client.post(f"/api/recruiter/applications/{self.application_id}/status", json={"status": "Shortlisted"}).status_code,
            200,
        )
        self.assertEqual(self.db.get_application_by_id(self.application_id)["status"], "Shortlisted")
        self.assertGreaterEqual(len(self.db.get_student_notifications(self.student_id)), 1)

        self.assertEqual(self.admin_client.post("/api/admin/login", json={"username": "admin", "password": "admin123"}).status_code, 200)
        for path in ("/admin/dashboard", "/admin/students", "/admin/recruiters", "/admin/jobs", "/admin/company-registrations"):
            self.assertEqual(self.admin_client.get(path).status_code, 200)
        self.assertEqual(self.admin_client.get(f"/admin/student/{self.student_id}").status_code, 200)

        rejected_registration = self.admin_client.post("/api/recruiter/register", json={
            "company_name": f"Migration Test Company {self.token}",
            "company_email": self.rejected_company_email,
            "company_phone": "5555555555",
            "company_website": "https://example.test",
            "industry": "Technology", "company_size": "1-10", "company_location": "Test City",
            "company_description": "Temporary cutover workflow record.",
            "recruiter_name": "Migration Tester", "recruiter_designation": "HR",
            "recruiter_contact": "5555555555", "recruiter_email": self.rejected_company_email,
            "login_email": self.rejected_company_email, "password": "CutoverTest123!", "confirm_password": "CutoverTest123!",
        })
        self.assertEqual(rejected_registration.status_code, 201)
        request_row = self.db.get_company_registration_by_login_email(self.rejected_company_email)
        self.assertIsNotNone(request_row)
        self.assertEqual(
            self.admin_client.post(f"/api/admin/company-registrations/{request_row['id']}/reject", json={"remarks": "Temporary cutover test"}).status_code,
            200,
        )
        self.assertEqual(self.db.get_company_registration_by_login_email(self.rejected_company_email)["status"], "Rejected")

        approved_registration = self.admin_client.post("/api/recruiter/register", json={
            "company_name": f"Migration Approved Company {self.token}",
            "company_email": self.approved_company_email,
            "company_phone": "5555555555",
            "company_website": "https://example.test",
            "industry": "Technology", "company_size": "1-10", "company_location": "Test City",
            "company_description": "Temporary approved cutover workflow record.",
            "recruiter_name": "Migration Approver", "recruiter_designation": "HR",
            "recruiter_contact": "5555555555", "recruiter_email": self.approved_company_email,
            "login_email": self.approved_company_email, "password": "CutoverTest123!", "confirm_password": "CutoverTest123!",
        })
        self.assertEqual(approved_registration.status_code, 201)
        approved_request = self.db.get_company_registration_by_login_email(self.approved_company_email)
        self.assertEqual(
            self.admin_client.post(f"/api/admin/company-registrations/{approved_request['id']}/approve", json={"remarks": "Temporary cutover test"}).status_code,
            200,
        )
        self.assertEqual(self.db.get_company_registration_by_login_email(self.approved_company_email)["status"], "Approved")
        approved_recruiter = self.db.get_recruiter_by_email(self.approved_company_email)
        self.assertIsNotNone(approved_recruiter)
        self.assertEqual(self.admin_client.post(f"/api/admin/recruiters/{approved_recruiter['id']}/delete").status_code, 200)

        self.assertEqual(self.admin_client.post(f"/api/admin/students/{self.student_id}/delete").status_code, 200)
        self.assertIsNone(self.db.get_student_by_id(self.student_id))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
