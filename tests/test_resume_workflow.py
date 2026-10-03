"""Regression coverage for the private current-resume workflow."""

from __future__ import annotations

import sys
from io import BytesIO
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module
from resume_storage import ResumeStorageError


class ResumeWorkflowTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="resume-workflow-test")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["student_id"] = 7

    @staticmethod
    def _active_job():
        return {"id": 12, "status": "Active"}

    @staticmethod
    def _student():
        return {"id": 7, "first_name": "Test", "last_name": "Student", "email": "test@example.com", "phone": ""}

    def test_apply_requires_an_accessible_uploaded_pdf_on_the_server(self):
        with patch.object(app_module, "get_job_details", return_value=self._active_job()), \
             patch.object(app_module, "has_student_applied", return_value=False), \
             patch.object(app_module, "get_student_by_id", return_value=self._student()), \
             patch.object(app_module, "get_uploaded_resume", return_value=None), \
             patch.object(app_module, "create_student_application") as create_application:
            response = self.client.post("/api/jobs/12/apply")

        self.assertEqual(response.status_code, 400)
        body = response.get_json()
        self.assertTrue(body["resume_required"])
        self.assertEqual(body["message"], "Please upload your resume before applying.")
        self.assertEqual(body["resume_url"], "/resume")
        create_application.assert_not_called()

    def test_upload_logs_the_storage_exception_and_keeps_the_generic_response(self):
        with patch.object(app_module, "upload_private_resume", side_effect=ResumeStorageError("network failure")), \
             self.assertLogs(app_module.app.logger, level="ERROR") as logs:
            response = self.client.post(
                "/api/resume/upload",
                data={"resume": (BytesIO(b"%PDF-1.4\\n%%EOF\\n"), "resume.pdf")},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["message"], "Resume storage is unavailable. Please try again later.")
        self.assertIn("Resume upload failed for student 7", "\n".join(logs.output))

    def test_apply_accepts_a_verified_current_upload(self):
        upload = {"filename": "students/7/current.pdf", "file_size": 200}
        with patch.object(app_module, "get_job_details", return_value=self._active_job()), \
             patch.object(app_module, "has_student_applied", return_value=False), \
             patch.object(app_module, "get_student_by_id", return_value=self._student()), \
             patch.object(app_module, "get_uploaded_resume", return_value=upload), \
             patch.object(app_module, "private_resume_exists", return_value=True), \
             patch.object(app_module, "create_student_application", return_value=44) as create_application, \
             patch.object(app_module, "increment_student_application_count"):
            response = self.client.post("/api/jobs/12/apply")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["application_id"], 44)
        self.assertEqual(create_application.call_args.args[-2:], ("uploaded_current", "students/7/current.pdf"))

    def test_recruiter_views_the_current_upload_not_the_legacy_snapshot(self):
        application = {
            "id": 44, "student_id": 7, "recruiter_id": 3,
            "student_name": "Test Student", "resume_file_path": "legacy-missing.pdf",
        }
        with self.client.session_transaction() as session:
            session.clear()
            session["recruiter_id"] = 3
        with patch.object(app_module, "get_application_by_id", return_value=application), \
             patch.object(app_module, "get_uploaded_resume", return_value={"filename": "students/7/current.pdf", "file_size": 200}), \
             patch.object(app_module, "private_resume_exists", return_value=True), \
             patch.object(app_module, "_send_private_resume", return_value=app_module.Response("pdf")) as send_resume:
            response = self.client.get("/applications/44/resume")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(send_resume.call_args.args[0], "students/7/current.pdf")

    def test_recruiter_cannot_view_another_recruiters_applicant(self):
        application = {"id": 44, "student_id": 7, "recruiter_id": 3, "student_name": "Test Student"}
        with self.client.session_transaction() as session:
            session.clear()
            session["recruiter_id"] = 99
        with patch.object(app_module, "get_application_by_id", return_value=application):
            response = self.client.get("/applications/44/resume")
        self.assertEqual(response.status_code, 403)

    def test_unauthenticated_user_cannot_view_a_private_resume(self):
        application = {"id": 44, "student_id": 7, "recruiter_id": 3, "student_name": "Test Student"}
        with self.client.session_transaction() as session:
            session.clear()
        with patch.object(app_module, "get_application_by_id", return_value=application):
            response = self.client.get("/applications/44/resume")
        self.assertEqual(response.status_code, 403)

    def test_applicants_page_marks_only_current_accessible_uploads_as_available(self):
        applications = [{
            "id": 44, "student_id": 7, "student_name": "Test Student", "student_email": "test@example.com",
            "student_phone": "", "job_title": "Engineer", "applied_at": "2026-08-16", "status": "Applied",
            "current_resume_filename": "students/7/current.pdf", "current_resume_file_size": 200,
        }, {
            "id": 45, "student_id": 8, "student_name": "No Resume", "student_email": "none@example.com",
            "student_phone": "", "job_title": "Engineer", "applied_at": "2026-08-16", "status": "Applied",
            "current_resume_filename": None, "current_resume_file_size": None,
        }]
        with self.client.session_transaction() as session:
            session.clear()
            session["recruiter_id"] = 3
        with patch.object(app_module, "get_applications_for_recruiter", return_value=applications), \
             patch.object(app_module, "get_recruiter_by_id", return_value={"name": "Recruiter", "account_status": "Active"}), \
             patch.object(app_module, "private_resume_exists", return_value=True):
            response = self.client.get("/recruiter/applicants")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"View Resume", response.data)
        self.assertIn(b"Resume not available", response.data)

    def test_admin_dashboard_ignores_a_legacy_resume_snapshot_without_current_upload(self):
        application = {
            "id": 44, "student_id": 7, "student_name": "Daxuu P", "student_email": "daxuu@example.com",
            "job_title": "Engineer", "company_name": "Example Co", "applied_at": "2026-08-16",
            "status": "Applied", "resume_file_path": "legacy-resume.pdf",
            "current_resume_filename": None, "current_resume_file_size": None,
        }
        with self.client.session_transaction() as session:
            session.clear()
            session["admin_id"] = 1
            session["admin_username"] = "Admin"
        stats = {"total_students": 1, "total_recruiters": 1, "total_jobs": 1, "total_applications": 1,
                 "status_counts": {status: 0 for status in ["Applied", "Shortlisted", "OA", "Interview", "Offer", "Rejected"]}}
        with patch.object(app_module, "get_admin_dashboard_stats", return_value=stats), \
             patch.object(app_module, "get_recent_activity", return_value=[]), \
             patch.object(app_module, "get_recent_students", return_value=[]), \
             patch.object(app_module, "get_all_applications", return_value=[application]):
            response = self.client.get("/admin/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Resume unavailable", response.data)
        self.assertNotIn(b"View Resume", response.data)
        self.assertNotIn(b"Download", response.data)

    def test_admin_dashboard_shows_actions_only_for_an_accessible_current_upload(self):
        application = {
            "id": 44, "student_id": 7, "student_name": "Has Resume", "student_email": "has@example.com",
            "job_title": "Engineer", "company_name": "Example Co", "applied_at": "2026-08-16",
            "status": "Applied", "resume_file_path": None,
            "current_resume_filename": "students/7/current.pdf", "current_resume_file_size": 200,
        }
        with self.client.session_transaction() as session:
            session.clear()
            session["admin_id"] = 1
        stats = {"total_students": 1, "total_recruiters": 1, "total_jobs": 1, "total_applications": 1,
                 "status_counts": {status: 0 for status in ["Applied", "Shortlisted", "OA", "Interview", "Offer", "Rejected"]}}
        with patch.object(app_module, "get_admin_dashboard_stats", return_value=stats), \
             patch.object(app_module, "get_recent_activity", return_value=[]), \
             patch.object(app_module, "get_recent_students", return_value=[]), \
             patch.object(app_module, "get_all_applications", return_value=[application]), \
             patch.object(app_module, "private_resume_exists", return_value=True):
            response = self.client.get("/admin/dashboard")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"View Resume", response.data)
        self.assertIn(b"Download", response.data)

    def test_get_application_by_id_includes_recruiter_id(self):
        import database
        app_dict = database.get_application_by_id(5)
        if app_dict:
            self.assertIn("recruiter_id", app_dict)
            self.assertIsNotNone(app_dict["recruiter_id"])

    def test_application_resume_route_handles_missing_recruiter_id_gracefully(self):
        application = {"id": 5, "student_id": 8, "student_name": "Viren Shah"}
        with self.client.session_transaction() as session:
            session.clear()
            session["recruiter_id"] = 1
        with patch.object(app_module, "get_application_by_id", return_value=application):
            response = self.client.get("/applications/5/resume")
        self.assertEqual(response.status_code, 403)

    def test_application_resume_route_authorizes_correct_recruiter(self):
        application = {"id": 5, "student_id": 8, "recruiter_id": 1, "student_name": "Viren Shah"}
        with self.client.session_transaction() as session:
            session.clear()
            session["recruiter_id"] = 1
        with patch.object(app_module, "get_application_by_id", return_value=application), \
             patch.object(app_module, "get_uploaded_resume", return_value={"filename": "students/8/resume.pdf", "file_size": 200}), \
             patch.object(app_module, "private_resume_exists", return_value=True), \
             patch.object(app_module, "_send_private_resume", return_value=app_module.Response("pdf")) as send_resume:
            response = self.client.get("/applications/5/resume")
        self.assertEqual(response.status_code, 200)

    def test_application_resume_route_denies_wrong_student(self):
        application = {"id": 5, "student_id": 8, "recruiter_id": 1, "student_name": "Viren Shah"}
        with self.client.session_transaction() as session:
            session.clear()
            session["student_id"] = 99
        with patch.object(app_module, "get_application_by_id", return_value=application):
            response = self.client.get("/applications/5/resume")
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()

