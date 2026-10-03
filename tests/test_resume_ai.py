"""
Unit tests for the Resume AI scoring engine and routes in CareerCompass.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module
from resume_ai import (
    compute_ats_compatibility,
    compute_keyword_density,
    compute_content_quality,
    compute_impact_statements,
    compute_formatting,
    analyze_resume_ai,
)


class TestResumeAIService(unittest.TestCase):
    def test_resume_ai_scoring_engine_direct(self):
        structured_data = {
            "personal": {"name": "Alex Morgan", "email": "alex@example.com", "phone": "+91 98765 43210"},
            "skills": ["Python", "Flask", "PostgreSQL", "JavaScript", "Docker", "Git"],
            "education": [{"degree": "B.Tech Computer Science", "institution": "Tech University", "date": "2020 - 2024"}],
            "experience": [{
                "role": "Software Engineer Intern",
                "organization": "Innovate Tech",
                "duration": "2023 - 2024",
                "description": [
                    "Led development of core REST APIs, improving latency by 35% for 100k+ active users.",
                    "Architected SQL queries and automated deployment pipelines.",
                ],
            }],
            "projects": [{
                "name": "CareerCompass",
                "technologies": ["Python", "Flask", "PostgreSQL"],
                "description": ["Built a responsive job portal with live PDF preview."],
            }],
            "certifications": [{"name": "AWS Certified Developer", "issuer": "Amazon", "date": "2023"}],
            "missing_fields": [],
            "missing_sections": [],
            "incomplete_sections": [],
        }

        mock_analysis = {"status": "completed", "structured": structured_data}
        res = analyze_resume_ai(mock_analysis)

        self.assertEqual(res["status"], "completed")
        self.assertIn("overall_score", res)
        self.assertGreaterEqual(res["overall_score"], 70)
        self.assertIn("metrics", res)
        metrics = res["metrics"]
        self.assertGreaterEqual(metrics["ats_compatibility"], 70)
        self.assertGreaterEqual(metrics["keyword_density"], 60)
        self.assertGreaterEqual(metrics["content_quality"], 80)
        self.assertGreaterEqual(metrics["impact_statements"], 70)
        self.assertGreaterEqual(metrics["formatting"], 80)

        self.assertIn("suggestions", res)
        # Verify non-fabrication: suggestions should be structured dicts
        for sug in res["suggestions"]:
            self.assertIn("type", sug)
            self.assertIn("title", sug)
            self.assertIn("description", sug)


class TestResumeAIRoutes(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="resume-ai-test")
        self.client = app_module.app.test_client()

    def test_resume_ai_unauthenticated(self):
        res = self.client.get("/resume-ai")
        self.assertEqual(res.status_code, 302)

        res_api = self.client.get("/api/resume-ai/analysis")
        self.assertEqual(res_api.status_code, 302)

    def test_resume_ai_no_uploaded_resume(self):
        with self.client.session_transaction() as session:
            session["student_id"] = 999999

        res = self.client.get("/api/resume-ai/analysis")
        self.assertEqual(res.status_code, 404)
        data = res.get_json()
        self.assertFalse(data["success"])
        self.assertFalse(data["has_resume"])


if __name__ == "__main__":
    unittest.main()
