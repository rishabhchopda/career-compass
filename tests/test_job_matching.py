"""Tests for Step 4 Resume ↔ Job Matching / Job Analysis."""

import json
import unittest
from unittest.mock import patch
from datetime import datetime

import app as flask_app
import database
from job_matching import (
    compare_resume_to_job,
    extract_job_requirements,
    calculate_candidate_experience_years,
    evaluate_experience_fit,
    evaluate_education_fit,
    find_relevant_projects,
)


class JobMatchingEngineTests(unittest.TestCase):
    def setUp(self):
        self.sample_job = {
            "id": 1,
            "title": "Python Flask Developer",
            "job_type": "Full-Time",
            "location": "Remote",
            "experience": "1 year",
            "skills": "Python, Flask, SQL, PostgreSQL",
            "description": "Required skills: Python, Flask, SQL, PostgreSQL. Preferred: Docker. Education: B.Tech in Computer Science.",
            "status": "Active",
        }

        self.sample_resume_analysis = {
            "id": 10,
            "uploaded_resume_id": 100,
            "normalized_skills": ["python", "flask", "sql", "mysql", "html", "css", "javascript"],
            "extracted_data": {
                "personal": {"name": "Test Student", "email": "test@student.com", "phone": "1234567890"},
                "skills": ["Python", "Flask", "SQL", "MySQL", "HTML", "CSS", "JavaScript"],
                "education": [
                    {
                        "degree": "B.Tech",
                        "institution": "Indus University",
                        "field": "Computer Science",
                        "dates": "2021 - 2025",
                    }
                ],
                "experience": [
                    {
                        "role": "Web Development Intern",
                        "organization": "Indus University",
                        "duration": "May 2025 - Aug 2025",
                        "description": ["Created web applications using Python and Flask."],
                    }
                ],
                "projects": [
                    {
                        "name": "Inventory Management",
                        "duration": "2025",
                        "description": ["Created inventory tool with Python, Flask, SQL."],
                        "technologies": ["Python", "Flask", "SQL"],
                    }
                ],
            },
            "status": "completed",
        }

    def test_1_exact_skill_match(self):
        analysis = {
            "normalized_skills": ["python", "flask"],
            "extracted_data": {},
        }
        job = {"skills": "Python, Flask", "description": "Required skills: Python, Flask"}
        res = compare_resume_to_job(analysis, job)
        self.assertIn("Python", res["skills_breakdown"]["matched_required"])
        self.assertIn("Flask", res["skills_breakdown"]["matched_required"])
        self.assertEqual(len(res["skills_breakdown"]["missing_required"]), 0)

    def test_2_normalized_skill_match(self):
        analysis = {
            "normalized_skills": ["javascript", "nodejs", "react"],
            "extracted_data": {},
        }
        job = {"skills": "JS, Node.js, ReactJS", "description": "Required: JS, Node.js, ReactJS"}
        res = compare_resume_to_job(analysis, job)
        self.assertEqual(set(res["skills_breakdown"]["matched_required"]), {"JavaScript", "Node.js", "React"})

    def test_3_java_vs_javascript_false_positive_prevention(self):
        """Java skill must NOT match JavaScript in resume or job."""
        java_resume = {"normalized_skills": ["java"], "extracted_data": {}}
        js_job = {"skills": "JavaScript", "description": "Required: JavaScript"}
        res = compare_resume_to_job(java_resume, js_job)
        self.assertNotIn("JavaScript", res["skills_breakdown"]["matched_required"])
        self.assertIn("JavaScript", res["skills_breakdown"]["missing_required"])

    def test_4_sql_vs_mysql_postgresql_distinction(self):
        """SQL alone must NOT automatically mean PostgreSQL is matched."""
        sql_resume = {"normalized_skills": ["sql", "mysql"], "extracted_data": {}}
        job = {"skills": "SQL, PostgreSQL", "description": "Required: SQL, PostgreSQL"}
        res = compare_resume_to_job(sql_resume, job)
        self.assertIn("SQL", res["skills_breakdown"]["matched_required"])
        self.assertIn("PostgreSQL", res["skills_breakdown"]["missing_required"])

    def test_5_missing_required_skills(self):
        analysis = {"normalized_skills": ["python"], "extracted_data": {}}
        job = {"skills": "Python, Flask, Docker", "description": "Required: Python, Flask, Docker"}
        res = compare_resume_to_job(analysis, job)
        self.assertEqual(res["skills_breakdown"]["matched_required"], ["Python"])
        self.assertEqual(set(res["skills_breakdown"]["missing_required"]), {"Flask", "Docker"})

    def test_6_preferred_skills(self):
        analysis = {"normalized_skills": ["python", "docker"], "extracted_data": {}}
        job = {"skills": "Python", "description": "Required: Python. Preferred: Docker, Kubernetes"}
        res = compare_resume_to_job(analysis, job)
        self.assertIn("Docker", res["skills_breakdown"]["matched_preferred"])
        self.assertIn("Kubernetes", res["skills_breakdown"]["missing_preferred"])

    def test_7_no_explicit_education_requirement(self):
        job = {"skills": "Python", "description": "Required: Python"}
        res = compare_resume_to_job(self.sample_resume_analysis, job)
        self.assertEqual(res["education_fit"]["status"], "unavailable")
        # Education weight is transparently redistributed
        self.assertIsNone(res["component_scores"]["education"]["score"])

    def test_8_education_requirement_satisfied(self):
        job = {"skills": "Python", "description": "Required: Python. Education: B.Tech Computer Science"}
        res = compare_resume_to_job(self.sample_resume_analysis, job)
        self.assertEqual(res["education_fit"]["status"], "satisfied")
        self.assertEqual(res["component_scores"]["education"]["score"], 100.0)

    def test_9_education_requirement_unavailable(self):
        reqs = extract_job_requirements({"skills": "Python", "description": "No degree mentioned"})
        self.assertIsNone(reqs["education_req"])
        fit = evaluate_education_fit(self.sample_resume_analysis["extracted_data"]["education"], reqs["education_req"])
        self.assertEqual(fit["status"], "unavailable")

    def test_10_experience_requirement_satisfied(self):
        exp_entries = [
            {"duration": "Jan 2023 - Jan 2025", "description": []}
        ]
        years = calculate_candidate_experience_years(exp_entries)
        self.assertGreaterEqual(years, 2.0)
        fit = evaluate_experience_fit(years, 1.0)
        self.assertEqual(fit["status"], "satisfied")

    def test_11_experience_requirement_unavailable(self):
        fit = evaluate_experience_fit(0.33, None)
        self.assertEqual(fit["status"], "unavailable")
        self.assertIsNone(fit["score"])

    def test_12_relevant_project_detection(self):
        projects = self.sample_resume_analysis["extracted_data"]["projects"]
        relevant, score = find_relevant_projects(projects, ["python", "flask", "sql"])
        self.assertEqual(len(relevant), 1)
        self.assertEqual(relevant[0]["name"], "Inventory Management")
        self.assertEqual(score, 75.0)

    def test_13_unavailable_job_requirement_handling(self):
        """When job has no exp/edu req, weight is redistributed and no score penalty incurred."""
        minimal_job = {"skills": "Python", "description": "Required: Python"}
        res = compare_resume_to_job(self.sample_resume_analysis, minimal_job)
        # Active components: Skills=75% of weight (100%), Projects=25% of weight (75%) -> 94%
        self.assertGreaterEqual(res["overall_match_percentage"], 90)

    def test_14_deterministic_score_calculation(self):
        res1 = compare_resume_to_job(self.sample_resume_analysis, self.sample_job)
        res2 = compare_resume_to_job(self.sample_resume_analysis, self.sample_job)
        self.assertEqual(res1["overall_match_percentage"], res2["overall_match_percentage"])
        self.assertEqual(res1["overall_match_percentage"], 69)
        self.assertEqual(res1["heading"], "69% Resume Match")
        self.assertEqual(res1["caption"], "Based on skills, experience, education and projects found in your resume.")

    def test_15_score_component_calculation(self):
        res = compare_resume_to_job(self.sample_resume_analysis, self.sample_job)
        comps = res["component_scores"]
        self.assertEqual(comps["skills"]["score"], 75.0)
        self.assertEqual(comps["education"]["score"], 100.0)
        self.assertEqual(comps["projects"]["score"], 75.0)
        self.assertIn("experience", comps)

    def test_16_overlapping_experience_merging(self):
        """Overlapping jobs must be merged so candidate isn't double-counted."""
        overlapping_exp = [
            {"duration": "Jan 2024 - Dec 2024", "description": []},
            {"duration": "Jun 2024 - Dec 2024", "description": []},
        ]
        years = calculate_candidate_experience_years(overlapping_exp)
        self.assertEqual(years, 1.0)


class JobMatchingWebRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = flask_app.app
        self.client = self.app.test_client()
        self.app.config["TESTING"] = True

    @patch("app.get_job_details")
    @patch("app.get_resume_analysis_for_student")
    @patch("app.student_has_any_resume")
    @patch("app.is_job_saved")
    @patch("app.has_student_applied")
    def test_17_student_without_resume_state(self, mock_applied, mock_saved, mock_has_resume, mock_analysis, mock_job):
        mock_job.return_value = {
            "id": 5, "title": "Backend Eng", "job_type": "Full-Time",
            "location": "Remote", "salary": "80k", "experience": "1 year",
            "description": "Python job", "status": "Active", "skills": "Python"
        }
        mock_saved.return_value = False
        mock_applied.return_value = False
        mock_has_resume.return_value = {"has_resume": False, "builder": False, "uploaded": False}
        mock_analysis.return_value = None

        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

        response = self.client.get("/jobs/5")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"resumeMatchSection", response.data)

        # Check API endpoint state
        api_res = self.client.get("/api/jobs/5/match")
        self.assertEqual(api_res.status_code, 200)
        data = api_res.get_json()
        self.assertTrue(data["success"])
        self.assertFalse(data["has_analysis"])

    @patch("app.get_job_details")
    @patch("app.get_resume_analysis_for_student")
    @patch("app.student_has_any_resume")
    @patch("app.is_job_saved")
    @patch("app.has_student_applied")
    def test_18_student_with_analysis_receives_match(self, mock_applied, mock_saved, mock_has_resume, mock_analysis, mock_job):
        mock_job.return_value = {
            "id": 5, "title": "Backend Eng", "job_type": "Full-Time",
            "location": "Remote", "salary": "80k", "experience": "Freshers",
            "description": "Required skills: Python", "status": "Active", "skills": "Python"
        }
        mock_saved.return_value = False
        mock_applied.return_value = False
        mock_has_resume.return_value = {"has_resume": True, "builder": False, "uploaded": True}
        mock_analysis.return_value = {
            "id": 1,
            "normalized_skills": ["python"],
            "extracted_data": {"skills": ["Python"]},
            "status": "completed",
        }

        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

        response = self.client.get("/jobs/5")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"resumeMatchSection", response.data)

        # Check API endpoint
        api_res = self.client.get("/api/jobs/5/match")
        self.assertEqual(api_res.status_code, 200)
        data = api_res.get_json()
        self.assertTrue(data["success"])
        self.assertTrue(data["has_analysis"])
        self.assertIn("overall_match_percentage", data["match"])

    @patch("app.get_job_details")
    @patch("app.student_has_any_resume")
    @patch("app.is_job_saved")
    @patch("app.has_student_applied")
    def test_19_existing_job_detail_page_remains_functional(self, mock_applied, mock_saved, mock_has_resume, mock_job):
        mock_job.return_value = {
            "id": 8, "title": "Fullstack Dev", "job_type": "Full-Time",
            "location": "Chicago", "salary": "100k", "experience": "2 years",
            "description": "Fullstack job", "status": "Active", "skills": "Node.js"
        }
        mock_saved.return_value = False
        mock_applied.return_value = False
        mock_has_resume.return_value = {"has_resume": False}

        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

        response = self.client.get("/jobs/8")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Fullstack Dev", response.data)
        self.assertIn(b"Chicago", response.data)

    @patch("app.get_job_details")
    @patch("app.get_student_by_id")
    @patch("app.get_uploaded_resume")
    @patch("app._uploaded_resume_is_usable")
    @patch("app.create_student_application")
    @patch("app.increment_student_application_count")
    def test_20_existing_application_flow_remains_functional(
        self, mock_inc, mock_create_app, mock_usable, mock_uploaded, mock_student, mock_job
    ):
        mock_job.return_value = {"id": 8, "status": "Active"}
        mock_student.return_value = {"id": 42, "first_name": "Test", "last_name": "Student", "email": "t@s.com", "phone": "123"}
        mock_uploaded.return_value = {"filename": "resume.pdf"}
        mock_usable.return_value = True
        mock_create_app.return_value = 101

        with self.client.session_transaction() as sess:
            sess["student_id"] = 42

        response = self.client.post("/api/jobs/8/apply")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
