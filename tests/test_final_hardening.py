"""Focused regressions for the final production-hardening pass."""

import time
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module
from resume_storage import ResumeStorageError


class CsrfProtectionTests(unittest.TestCase):
    def setUp(self):
        self.app = app_module.app
        self.previous = self.app.config["CSRF_ENFORCE_IN_TESTS"]
        self.app.config.update(TESTING=True, CSRF_ENFORCE_IN_TESTS=True, SECRET_KEY="csrf-test")
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.config["CSRF_ENFORCE_IN_TESTS"] = self.previous

    def _token(self, **session_values):
        token = "valid-csrf-token"
        with self.client.session_transaction() as stored:
            stored.update(session_values)
            stored["_csrf_token"] = token
            stored["_csrf_issued_at"] = int(time.time())
        return token

    def test_html_pages_publish_token_and_fetch_helper(self):
        response = self.client.get("/login")
        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="csrf-token"', page)
        self.assertIn('/static/js/csrf.js', page)

    def test_student_json_mutation_rejects_missing_and_invalid_tokens(self):
        self._token(student_id=10)
        with patch.object(app_module, "save_resume_data") as save:
            missing = self.client.post("/api/resume/save", json={"resume": {}})
            invalid = self.client.post("/api/resume/save", json={"resume": {}}, headers={"X-CSRF-Token": "wrong"})
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(missing.get_json()["error"], "csrf_failed")
        save.assert_not_called()

    def test_valid_tokens_protect_student_recruiter_and_admin_mutations(self):
        token = self._token(student_id=10)
        with patch.object(app_module, "save_resume_data") as save:
            response = self.client.post("/api/resume/save", json={"resume": {}}, headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 200)
        save.assert_called_once()

        token = self._token(recruiter_id=20)
        with patch.object(app_module, "get_recruiter_by_id", return_value={"id": 20, "account_status": "Active"}), \
             patch.object(app_module, "delete_job", return_value=True) as delete:
            response = self.client.post("/api/recruiter/jobs/3/delete", headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 200)
        delete.assert_called_once_with(3, 20)

        token = self._token(admin_id=30)
        with patch.object(app_module, "admin_delete_job", return_value=True) as delete:
            response = self.client.post("/api/admin/jobs/4/delete", headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 200)
        delete.assert_called_once_with(4)

    def test_unauthenticated_mutation_is_rejected(self):
        token = self._token()
        response = self.client.post("/api/resume/save", json={"resume": {}}, headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])


class FinalHardeningRegressionTests(unittest.TestCase):
    def test_production_defaults_are_safe(self):
        self.assertFalse(app_module.app.config["DEBUG"])
        self.assertTrue(app_module.app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(app_module.app.config["SESSION_COOKIE_SAMESITE"], "Lax")

    def test_resume_ai_does_not_replace_zero_scores_with_fake_defaults(self):
        source = Path("static/js/resume_ai.js").read_text(encoding="utf-8")
        self.assertIn("m.ats_compatibility ?? 0", source)
        self.assertNotIn("m.ats_compatibility || 75", source)
        self.assertNotIn("m.keyword_density || 70", source)

    def test_creative_template_generates_its_own_pdf(self):
        import fitz

        resume = {"personal": {"name": "Creative Candidate", "email": "candidate@example.test"}, "skills": ["Python"]}
        pdf = app_module._generate_pdf_bytes(resume, "creative")
        self.assertTrue(pdf.startswith(b"%PDF-"))
        document = fitz.open(stream=pdf, filetype="pdf")
        self.assertIn("Creative Candidate", "".join(page.get_text() for page in document))

    def test_no_resume_dashboard_has_no_profile_skill_match_fallback(self):
        student = {"id": 1, "skills": "Python, SQL", "target_role": "Engineer", "job_preference": "Both"}
        jobs = [{"id": 2, "skills": "Python", "title": "Engineer", "job_type": "Full-Time", "created_at": "2026-01-01"}]
        with patch.object(app_module, "get_canonical_job_matches_for_student", return_value=(False, [])):
            self.assertEqual(app_module.get_dashboard_job_matches(student, jobs), [])

    def test_resume_delete_keeps_metadata_when_storage_deletion_fails(self):
        app = app_module.app
        old_enforce = app.config["CSRF_ENFORCE_IN_TESTS"]
        app.config.update(TESTING=True, CSRF_ENFORCE_IN_TESTS=False, SECRET_KEY="delete-test")
        client = app.test_client()
        with client.session_transaction() as stored:
            stored["student_id"] = 1
        uploaded = {"filename": "students/1/current.pdf", "file_size": 100}
        with patch.object(app_module, "get_uploaded_resume", return_value=uploaded), \
             patch.object(app_module, "delete_private_resume", side_effect=ResumeStorageError("offline")), \
             patch.object(app_module, "delete_uploaded_resume") as delete_metadata:
            response = client.post("/api/resume/uploaded/delete")
        app.config["CSRF_ENFORCE_IN_TESTS"] = old_enforce
        self.assertEqual(response.status_code, 503)
        delete_metadata.assert_not_called()

    def test_resume_delete_reports_metadata_failure_after_storage_succeeds(self):
        app = app_module.app
        old_enforce = app.config["CSRF_ENFORCE_IN_TESTS"]
        app.config.update(TESTING=True, CSRF_ENFORCE_IN_TESTS=False, SECRET_KEY="delete-metadata-test")
        client = app.test_client()
        with client.session_transaction() as stored:
            stored["student_id"] = 1
        uploaded = {"filename": "students/1/current.pdf", "file_size": 100}
        with patch.object(app_module, "get_uploaded_resume", return_value=uploaded), \
             patch.object(app_module, "delete_private_resume"), \
             patch.object(app_module, "delete_uploaded_resume", return_value=False):
            response = client.post("/api/resume/uploaded/delete")
        app.config["CSRF_ENFORCE_IN_TESTS"] = old_enforce
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.get_json()["success"])

    def test_jobs_api_uses_sql_pagination_when_requested(self):
        app = app_module.app
        old_enforce = app.config["CSRF_ENFORCE_IN_TESTS"]
        app.config.update(TESTING=True, CSRF_ENFORCE_IN_TESTS=False, SECRET_KEY="pagination-test")
        client = app.test_client()
        with client.session_transaction() as stored:
            stored["student_id"] = 1
        with patch.object(app_module, "get_jobs_for_students", return_value=[] ) as jobs, \
             patch.object(app_module, "get_saved_job_ids", return_value=set()), \
             patch.object(app_module, "get_applied_job_ids", return_value=set()):
            response = client.get("/api/jobs?page=2&page_size=20")
        app.config["CSRF_ENFORCE_IN_TESTS"] = old_enforce
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["pagination"], {"page": 2, "page_size": 20, "has_more": False})
        self.assertEqual(jobs.call_args.args[-2:], (21, 20))

    def test_job_match_candidate_query_is_bounded(self):
        with patch.object(app_module, "get_jobs_for_students", return_value=[] ) as jobs:
            has_resume, matches = app_module.get_canonical_job_matches_for_student(1)
        self.assertFalse(has_resume)
        self.assertEqual(matches, [])
        self.assertEqual(jobs.call_args.kwargs["limit"], app_module.app.config["JOB_MATCH_MAX_JOBS"])
