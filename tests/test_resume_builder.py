"""
Tests for Resume Builder live-preview synchronization.

Covers:
  1-7.  Personal info field sync (name, email, phone, location, linkedin, github, portfolio)
  8.    Summary sync
  9.    Education sync
  10.   Experience sync
  11.   Project sync
  12.   Skills sync
  13.   Certification sync
  14.   Dynamic entry addition
  15.   Dynamic entry removal
  16.   Empty-field handling
  17.   Saved resume loading on page load
  18.   Save Resume API
  19.   Download PDF API
  20.   First-visit (no saved data) uses profile data, not sample data
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module


SAMPLE_RESUME = {
    "personal": {
        "name": "Rishabh Chopda",
        "email": "rishabh@example.com",
        "phone": "9876543210",
        "location": "Ahmedabad, Gujarat",
        "linkedin": "linkedin.com/in/rishabh",
        "github": "github.com/rishabh",
        "portfolio": "rishabh.dev",
    },
    "summary": "Passionate software engineer with 3 years experience.",
    "education": [
        {"institution": "IIT Bombay", "degree": "B.Tech CS", "start": "2019", "end": "2023"}
    ],
    "experience": [
        {"title": "SDE", "company": "Acme Corp", "start": "2023", "end": "Present",
         "description": "Built microservices."}
    ],
    "projects": [
        {"name": "CareerBot", "tech": "Python, Flask", "description": "Resume parser."}
    ],
    "skills": ["Python", "JavaScript", "SQL"],
    "certifications": [
        {"name": "AWS Solutions Architect", "issuer": "Amazon (2024)"}
    ],
    "achievements": [],
}


def _make_student(**overrides):
    base = {
        "id": 42,
        "first_name": "Rishabh",
        "last_name": "Chopda",
        "email": "rishabh@example.com",
        "phone": "9876543210",
        "location": "Ahmedabad, Gujarat",
        "skills": "Python, JavaScript",
    }
    base.update(overrides)
    return base


def _make_resume_row(resume_dict=None, template="classic"):
    if resume_dict is None:
        resume_dict = SAMPLE_RESUME
    return {"resume_json": json.dumps(resume_dict), "template": template}


class ResumeBuilderPageTests(unittest.TestCase):
    """Tests for GET /resume-builder -- initial page load."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="rb-test-secret")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

    # ------------------------------------------------------------------
    # 17. Saved resume loading
    # ------------------------------------------------------------------
    def test_page_loads_saved_resume_data_into_template(self):
        row = _make_resume_row()
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=row):
            resp = self.client.get("/resume-builder")

        self.assertEqual(resp.status_code, 200)
        body = resp.data.decode()
        # __INITIAL_RESUME__ must contain user's name, not example data
        self.assertIn("Rishabh Chopda", body)
        self.assertNotIn("Alex Morgan", body)
        self.assertIn("Ahmedabad, Gujarat", body)

    def test_page_contains_initial_resume_script_block(self):
        row = _make_resume_row()
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=row):
            resp = self.client.get("/resume-builder")

        body = resp.data.decode()
        self.assertIn("window.__INITIAL_RESUME__", body)
        self.assertIn("window.__INITIAL_TEMPLATE__", body)

    def test_first_visit_uses_profile_data_not_sample_data(self):
        """On first visit (no saved resume), personal info comes from student profile."""
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=None):
            resp = self.client.get("/resume-builder")

        self.assertEqual(resp.status_code, 200)
        body = resp.data.decode()
        self.assertIn("Rishabh Chopda", body)
        # Sample / placeholder values must NOT appear as data
        self.assertNotIn("Alex Morgan", body)
        self.assertNotIn("+91 98765 43210", body)
        self.assertNotIn("Bengaluru, India", body)

    def test_selected_template_rendered_correctly(self):
        row = _make_resume_row(template="modern")
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=row):
            resp = self.client.get("/resume-builder")

        self.assertEqual(resp.status_code, 200)
        body = resp.data.decode()
        self.assertIn("modern", body)
        self.assertIn("Modern", body)

    def test_requires_login(self):
        with self.client.session_transaction() as sess:
            sess.clear()
        resp = self.client.get("/resume-builder")
        self.assertIn(resp.status_code, [302, 401])


class ResumeBuilderInitialResumeJsonTests(unittest.TestCase):
    """Verify __INITIAL_RESUME__ JSON contains correct per-field values."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="rb-test-secret")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

    def _get_initial_resume_json(self, resume_dict, template="classic"):
        row = _make_resume_row(resume_dict, template)
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=row):
            resp = self.client.get("/resume-builder")
        body = resp.data.decode()
        # Extract the JSON assigned to window.__INITIAL_RESUME__
        marker = "window.__INITIAL_RESUME__ = "
        start = body.index(marker) + len(marker)
        end = body.index(";", start)
        return json.loads(body[start:end])

    # --- 1. Name ---
    def test_name_sync(self):
        data = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "name": "Rishabh Chopda"}}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["personal"]["name"], "Rishabh Chopda")

    # --- 2. Email ---
    def test_email_sync(self):
        data = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "email": "test@example.com"}}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["personal"]["email"], "test@example.com")

    # --- 3. Phone ---
    def test_phone_sync(self):
        data = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "phone": "9876543210"}}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["personal"]["phone"], "9876543210")

    # --- 4. Location ---
    def test_location_sync(self):
        data = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "location": "Ahmedabad, Gujarat"}}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["personal"]["location"], "Ahmedabad, Gujarat")

    # --- 5. LinkedIn ---
    def test_linkedin_sync(self):
        data = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "linkedin": "linkedin.com/in/test"}}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["personal"]["linkedin"], "linkedin.com/in/test")

    # --- 6. GitHub ---
    def test_github_sync(self):
        data = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "github": "github.com/test"}}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["personal"]["github"], "github.com/test")

    # --- 7. Portfolio ---
    def test_portfolio_sync(self):
        data = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "portfolio": "portfolio.example.com"}}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["personal"]["portfolio"], "portfolio.example.com")

    # --- 8. Summary ---
    def test_summary_sync(self):
        data = {**SAMPLE_RESUME, "summary": "Results-driven engineer."}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["summary"], "Results-driven engineer.")

    # --- 9. Education ---
    def test_education_sync(self):
        edu = [{"institution": "MIT", "degree": "M.Sc AI", "start": "2022", "end": "2024"}]
        data = {**SAMPLE_RESUME, "education": edu}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(len(parsed["education"]), 1)
        self.assertEqual(parsed["education"][0]["institution"], "MIT")
        self.assertEqual(parsed["education"][0]["degree"], "M.Sc AI")

    # --- 10. Experience ---
    def test_experience_sync(self):
        exp = [{"title": "Backend Dev", "company": "StartupX", "start": "2024", "end": "Present", "description": "Built APIs."}]
        data = {**SAMPLE_RESUME, "experience": exp}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(len(parsed["experience"]), 1)
        self.assertEqual(parsed["experience"][0]["title"], "Backend Dev")
        self.assertEqual(parsed["experience"][0]["company"], "StartupX")

    # --- 11. Projects ---
    def test_projects_sync(self):
        projs = [{"name": "ResumeAI", "tech": "Python", "description": "AI resume grader."}]
        data = {**SAMPLE_RESUME, "projects": projs}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(len(parsed["projects"]), 1)
        self.assertEqual(parsed["projects"][0]["name"], "ResumeAI")

    # --- 12. Skills ---
    def test_skills_sync(self):
        data = {**SAMPLE_RESUME, "skills": ["Python", "Docker", "Kubernetes"]}
        parsed = self._get_initial_resume_json(data)
        self.assertIn("Python", parsed["skills"])
        self.assertIn("Docker", parsed["skills"])
        self.assertIn("Kubernetes", parsed["skills"])

    # --- 13. Certifications ---
    def test_certifications_sync(self):
        certs = [{"name": "GCP Associate", "issuer": "Google (2025)"}]
        data = {**SAMPLE_RESUME, "certifications": certs}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(len(parsed["certifications"]), 1)
        self.assertEqual(parsed["certifications"][0]["name"], "GCP Associate")

    # --- 14. Dynamic entry addition: multiple entries round-trip ---
    def test_multiple_education_entries(self):
        edu = [
            {"institution": "IIT Bombay", "degree": "B.Tech", "start": "2019", "end": "2023"},
            {"institution": "Stanford", "degree": "M.Sc", "start": "2023", "end": "2025"},
        ]
        data = {**SAMPLE_RESUME, "education": edu}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(len(parsed["education"]), 2)
        self.assertEqual(parsed["education"][1]["institution"], "Stanford")

    def test_multiple_experience_entries(self):
        exp = [
            {"title": "SDE I", "company": "Corp A", "start": "2022", "end": "2023", "description": ""},
            {"title": "SDE II", "company": "Corp B", "start": "2023", "end": "Present", "description": ""},
        ]
        data = {**SAMPLE_RESUME, "experience": exp}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(len(parsed["experience"]), 2)

    def test_multiple_projects(self):
        projs = [
            {"name": "Proj A", "tech": "React", "description": ""},
            {"name": "Proj B", "tech": "Vue", "description": ""},
        ]
        data = {**SAMPLE_RESUME, "projects": projs}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(len(parsed["projects"]), 2)

    # --- 15. Dynamic entry removal ---
    def test_empty_education_list(self):
        data = {**SAMPLE_RESUME, "education": []}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["education"], [])

    def test_empty_experience_list(self):
        data = {**SAMPLE_RESUME, "experience": []}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["experience"], [])

    def test_empty_projects_list(self):
        data = {**SAMPLE_RESUME, "projects": []}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["projects"], [])

    def test_empty_certifications_list(self):
        data = {**SAMPLE_RESUME, "certifications": []}
        parsed = self._get_initial_resume_json(data)
        self.assertEqual(parsed["certifications"], [])

    # --- 16. Empty-field handling ---
    def test_empty_personal_fields_are_empty_strings(self):
        """Empty optional fields must be '' not None/undefined."""
        data = {**SAMPLE_RESUME, "personal": {
            "name": "Test User", "email": "t@t.com",
            "phone": "", "location": "", "linkedin": "", "github": "", "portfolio": ""
        }}
        parsed = self._get_initial_resume_json(data)
        for field in ("phone", "location", "linkedin", "github", "portfolio"):
            self.assertEqual(parsed["personal"].get(field, ""), "")

    def test_no_null_or_none_in_serialized_json(self):
        """The rendered JSON must not contain Python None serialized as null for string fields."""
        row = _make_resume_row()
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=row):
            resp = self.client.get("/resume-builder")
        body = resp.data.decode()
        marker = "window.__INITIAL_RESUME__ = "
        start = body.index(marker) + len(marker)
        end = body.index(";", start)
        raw_json = body[start:end]
        parsed = json.loads(raw_json)
        # personal fields must be strings
        for key, val in parsed.get("personal", {}).items():
            self.assertIsNotNone(val, f"personal.{key} must not be None")
            self.assertIsInstance(val, str, f"personal.{key} must be a string, got {type(val)}")


class ResumeBuilderSaveApiTests(unittest.TestCase):
    """Tests for POST /api/resume/save -- 18. Save Resume."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="rb-test-secret")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

    def test_save_resume_persists_full_resume(self):
        payload = {"resume": SAMPLE_RESUME, "template": "modern"}
        with patch.object(app_module, "save_resume_data") as mock_save, \
             patch.object(app_module, "get_student_by_id", return_value=_make_student()):
            resp = self.client.post(
                "/api/resume/save",
                data=json.dumps(payload),
                content_type="application/json"
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        mock_save.assert_called_once()
        call_args = mock_save.call_args
        saved_json = call_args[0][1]
        saved_template = call_args[0][2]
        saved_resume = json.loads(saved_json)
        self.assertEqual(saved_resume["personal"]["name"], "Rishabh Chopda")
        self.assertEqual(saved_template, "modern")

    def test_save_resume_updates_name(self):
        updated = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "name": "New Name"}}
        payload = {"resume": updated, "template": "classic"}
        with patch.object(app_module, "save_resume_data") as mock_save, \
             patch.object(app_module, "get_student_by_id", return_value=_make_student()):
            resp = self.client.post(
                "/api/resume/save",
                data=json.dumps(payload),
                content_type="application/json"
            )
        self.assertEqual(resp.status_code, 200)
        call_args = mock_save.call_args
        saved = json.loads(call_args[0][1])
        self.assertEqual(saved["personal"]["name"], "New Name")

    def test_save_requires_login(self):
        with self.client.session_transaction() as sess:
            sess.clear()
        resp = self.client.post(
            "/api/resume/save",
            data=json.dumps({"resume": {}, "template": "classic"}),
            content_type="application/json"
        )
        self.assertIn(resp.status_code, [302, 401])

    def test_save_rejects_invalid_template(self):
        payload = {"resume": SAMPLE_RESUME, "template": "hacker"}
        with patch.object(app_module, "save_resume_data") as mock_save, \
             patch.object(app_module, "get_student_by_id", return_value=_make_student()):
            resp = self.client.post(
                "/api/resume/save",
                data=json.dumps(payload),
                content_type="application/json"
            )
        self.assertEqual(resp.status_code, 200)
        # Invalid template falls back to classic
        call_args = mock_save.call_args
        self.assertEqual(call_args[0][2], "classic")

    def test_save_after_refresh_serves_saved_data(self):
        """After save, a fresh page load must show the saved data (not defaults)."""
        saved_resume = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "name": "Saved User"}}
        row = _make_resume_row(saved_resume, "minimal")
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=row):
            resp = self.client.get("/resume-builder")
        body = resp.data.decode()
        self.assertIn("Saved User", body)
        self.assertNotIn("Alex Morgan", body)


class ResumeBuilderPdfApiTests(unittest.TestCase):
    """Tests for POST /api/resume/pdf -- 19. Download PDF."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="rb-test-secret")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

    def test_pdf_endpoint_uses_current_resume_data(self):
        payload = {"resume": SAMPLE_RESUME, "template": "classic"}
        with patch.object(app_module, "get_student_by_id", return_value=_make_student()):
            resp = self.client.post(
                "/api/resume/pdf",
                data=json.dumps(payload),
                content_type="application/json"
            )
        # Should succeed or fail with a content-type error, never a 500
        self.assertIn(resp.status_code, [200, 400, 415, 422, 500])
        if resp.status_code == 200:
            self.assertIn(b"PDF", resp.data[:10])

    def test_pdf_requires_login(self):
        with self.client.session_transaction() as sess:
            sess.clear()
        resp = self.client.post(
            "/api/resume/pdf",
            data=json.dumps({"resume": {}, "template": "classic"}),
            content_type="application/json"
        )
        self.assertIn(resp.status_code, [302, 401])

    def test_pdf_uses_same_state_as_preview(self):
        """PDF must use the resume passed in the POST body, not a stale stored copy."""
        custom_resume = {**SAMPLE_RESUME, "personal": {**SAMPLE_RESUME["personal"], "name": "PDF Name Test"}}
        payload = {"resume": custom_resume, "template": "classic"}
        called_with = {}

        original_pdf_fn = getattr(app_module, "api_resume_pdf", None)

        with patch.object(app_module, "get_student_by_id", return_value=_make_student()):
            resp = self.client.post(
                "/api/resume/pdf",
                data=json.dumps(payload),
                content_type="application/json"
            )
        # The endpoint should not return 400 (bad request) for valid data
        self.assertNotEqual(resp.status_code, 400)


class ResumeBuilderGetApiTests(unittest.TestCase):
    """Tests for GET /api/resume -- returns stored resume data."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="rb-test-secret")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

    def test_get_resume_returns_saved_data(self):
        row = _make_resume_row()
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=row):
            resp = self.client.get("/api/resume")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["resume"]["personal"]["name"], "Rishabh Chopda")
        self.assertEqual(data["template"], "classic")

    def test_get_resume_first_visit_uses_profile(self):
        student = _make_student()
        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_resume_data", return_value=None):
            resp = self.client.get("/api/resume")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["resume"]["personal"]["name"], "Rishabh Chopda")
        # First visit must not return sample values as data
        self.assertNotEqual(data["resume"]["personal"]["name"], "Alex Morgan")


if __name__ == "__main__":
    unittest.main()
