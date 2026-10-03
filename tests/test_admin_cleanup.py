"""Regression coverage for Admin cleanup safeguards and presentation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module


class AdminCleanupTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="admin-cleanup-test")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["admin_id"] = 1
            session["admin_username"] = "Admin"

    @staticmethod
    def _registration(status="Pending", reason=""):
        return {
            "id": 9, "company_name": "Example Co", "company_email": "company@example.com",
            "company_phone": "1234567890", "company_website": "", "industry": "Technology",
            "company_size": "11-50", "company_location": "Remote", "company_description": "Example",
            "recruiter_name": "Recruiter Example", "recruiter_designation": "Manager",
            "recruiter_contact": "1234567890", "login_email": "login@example.com", "status": status,
            "submitted_at": "2026-08-20", "reviewed_at": "2026-08-21", "reviewed_by_username": "Admin",
            "admin_remarks": reason, "rejection_reason": reason,
        }

    def test_rejection_requires_a_nonempty_reason_before_database_review(self):
        with patch.object(app_module, "review_company_registration") as review:
            response = self.client.post("/api/admin/company-registrations/9/reject", json={"remarks": "  "})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["message"], "A rejection reason is required.")
        review.assert_not_called()

    def test_rejected_reason_can_be_saved_and_is_displayed_on_review(self):
        with patch.object(app_module, "update_company_rejection_reason", return_value={"result": "updated"}) as update:
            response = self.client.post(
                "/api/admin/company-registrations/9/rejection-reason", json={"remarks": "Missing business details."}
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(9, "Missing business details.")

        with patch.object(app_module, "get_company_registration_request", return_value=self._registration("Rejected", "Missing business details.")):
            review_page = self.client.get("/admin/company-registrations/9")
        self.assertEqual(review_page.status_code, 200)
        self.assertIn(b"Saved rejection reason", review_page.data)
        self.assertIn(b"Missing business details.", review_page.data)
        self.assertIn(b"Save Updated Reason", review_page.data)

    def test_admin_lists_have_no_edit_or_coming_soon_actions_and_keep_confirmations(self):
        student = {"id": 7, "first_name": "Test", "last_name": "Student", "email": "test@example.com", "career_type": "Student", "target_role": "Engineer", "created_at": "2026-08-20"}
        recruiter = {"id": 3, "company_name": "Example Co", "email": "co@example.com", "account_status": "Active", "jobs_posted": 1}
        job = {"id": 8, "company_name": "Example Co", "title": "Engineer", "location": "Remote", "experience": "0-1", "status": "Active", "application_count": 0, "created_at": "2026-08-20"}
        pages = []
        with patch.object(app_module, "get_all_students", return_value=[student]):
            pages.append(self.client.get("/admin/students").data)
        with patch.object(app_module, "get_all_recruiters", return_value=[recruiter]):
            pages.append(self.client.get("/admin/recruiters").data)
        with patch.object(app_module, "get_all_jobs", return_value=[job]):
            pages.append(self.client.get("/admin/jobs").data)

        for page in pages:
            self.assertNotIn(b">Edit<", page)
            self.assertNotIn(b"data-soon", page)
            self.assertIn(b"deleteModalOverlay", page)
        self.assertIn(b"View", pages[2])

    def test_admin_job_view_is_read_only(self):
        job = {
            "id": 8, "company_name": "Example Co", "title": "Engineer", "location": "Remote",
            "job_type": "Full-Time", "experience": "0-1", "salary": "", "skills": "Python",
            "description": "Build reliable systems.", "status": "Active", "application_count": 0,
            "created_at": "2026-08-20",
        }
        with patch.object(app_module, "get_all_jobs", return_value=[job]):
            response = self.client.get("/admin/jobs/8")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Read-only job details", response.data)
        self.assertIn(b"Build reliable systems.", response.data)
        self.assertNotIn(b">Edit<", response.data)

    def test_admin_profile_completion_uses_current_profile_fields_and_skill_score_is_not_invented(self):
        student = {
            "id": 7, "first_name": "Test", "last_name": "Student", "email": "test@example.com",
            "career_type": "Student", "job_preference": "Both", "skills": "Python", "target_role": "Engineer",
            "phone": "", "website": "", "location": "",
        }
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_or_create_student_stats", return_value={"applications_sent": 0, "interviews_scheduled": 0}), \
             patch.object(app_module, "get_uploaded_resume", return_value=None):
            response = self.client.get("/admin/student/7")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"56%", response.data)
        self.assertIn(b"Missing: phone, website, location, resume", response.data)
        self.assertIn(b"Skill Score", response.data)
        self.assertIn(b"Unavailable", response.data)
        self.assertNotIn(b" / 100", response.data)


if __name__ == "__main__":
    unittest.main()
