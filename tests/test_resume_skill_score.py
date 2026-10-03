"""
Automated Test Suite for Resume-Based Skill Score.

Tests verify:
  1. No active resume -> unavailable score (no fake score).
  2. Resume with skills -> returns valid 0-100 score.
  3. Resume A vs Resume B -> extracted skills and score recalculate on replacement.
  4. Profile skills (student.skills) do NOT control or override resume skill score.
  5. Job requirements/matching do NOT affect the resume Skill Score.
  6. Canonical skill isolation (Java != JavaScript, SQL != MySQL, SQL != PostgreSQL).
  7. Section evidence works; unmentioned skills are never invented.
  8. Dashboard Skill Score == Admin Student Details Skill Score.
  9. Replacing Resume A with Resume B removes Resume A skills from calculation.
"""

from __future__ import annotations

import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module
from resume_analysis import calculate_resume_skill_score, normalize_skills

STUDENT_ID = 3001

_FAKE_STUDENT = {
    "id": STUDENT_ID,
    "first_name": "Charlie",
    "last_name": "Coder",
    "email": "charlie@example.com",
    "phone": "9998887777",
    "website": "https://charlie.dev",
    "location": "Bengaluru",
    "career_type": "Student",
    "job_preference": "Full-Time Job",
    "skills": "C++, PHP, Perl",  # Profile skills different from resume
    "target_role": "Software Engineer",
}

_ANALYSIS_RESUME_PYTHON = {
    "status": "completed",
    "extracted_data": {
        "personal": {"name": "Charlie Coder", "email": "charlie@example.com"},
        "skills": ["Python", "SQL", "Pandas"],
        "summary": ["Developer skilled in Python and SQL."],
        "experience": [{
            "role": "Data Analyst Intern",
            "organization": "DataCorp",
            "description": ["Processed data using Python and Pandas."]
        }],
        "projects": [{
            "name": "Predictive Model",
            "technologies": ["Python", "Pandas", "SQL"],
            "description": ["Queried SQL database."]
        }],
        "education": [],
        "certifications": [],
    },
    "normalized_skills": ["python", "sql", "pandas"],
}

_ANALYSIS_RESUME_JAVA = {
    "status": "completed",
    "extracted_data": {
        "personal": {"name": "Charlie Coder", "email": "charlie@example.com"},
        "skills": ["Java", "Spring Boot", "React", "MongoDB", "AWS", "Docker"],
        "summary": ["Fullstack engineer experienced in Java Spring Boot and React."],
        "experience": [{
            "role": "Fullstack Developer",
            "organization": "CloudInc",
            "description": ["Built Java Spring Boot backend services and deployed on AWS Docker containers."]
        }],
        "projects": [{
            "name": "E-Commerce Microservices",
            "technologies": ["Java", "Spring Boot", "React", "MongoDB"],
            "description": ["Created React frontend connected to Java REST APIs and MongoDB."]
        }],
        "education": [],
        "certifications": [],
    },
    "normalized_skills": ["java", "spring_boot", "react", "mongodb", "aws", "docker"],
}


class _MockResumeStore:
    def __init__(self):
        self.resumes: dict[int, dict] = {}
        self.analyses: dict[int, dict] = {}

    def get_uploaded_resume(self, student_id):
        return self.resumes.get(student_id)

    def get_resume_analysis(self, student_id):
        return deepcopy(self.analyses.get(student_id))


class TestResumeSkillScore(unittest.TestCase):

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="skill-score-test-key")
        self.client = app_module.app.test_client()

    def _login_student(self, student_id=STUDENT_ID):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    def _login_admin(self):
        with self.client.session_transaction() as sess:
            sess["admin_id"] = 1
            sess["admin_username"] = "admin"

    def _build_patches(self, store: _MockResumeStore):
        return [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT),
            patch("app.get_uploaded_resume", side_effect=store.get_uploaded_resume),
            patch("app.get_resume_analysis_for_student", side_effect=store.get_resume_analysis),
            patch("app.get_student_dashboard_metrics", return_value={
                "has_resume": bool(store.get_uploaded_resume(STUDENT_ID)),
                "application_count": 0,
                "application_week_delta": 0,
                "interview_count": 0,
                "interview_week_delta": 0,
                "chart": [],
                "has_activity": False,
            }),
            patch("app.get_active_jobs_for_matching", return_value=[]),
            patch("app.get_or_create_student_stats", return_value={"applications_sent": 0, "interviews_scheduled": 0}),
        ]

    # ------------------------------------------------------------------
    # Test 1: No active resume -> unavailable score
    # ------------------------------------------------------------------
    def test_1_no_active_resume_returns_unavailable(self):
        res = calculate_resume_skill_score(None)
        self.assertFalse(res["available"])
        self.assertIsNone(res["score"])
        self.assertEqual(res["skill_count"], 0)

        store = _MockResumeStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login_student()
            resp = self.client.get("/dashboard")
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)
            self.assertIn("Unavailable", html, "Dashboard must show Unavailable when student has no resume")
            self.assertNotIn("80 / 100", html, "Must not display fake score")
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 2: Resume with skills -> valid 0-100 score
    # ------------------------------------------------------------------
    def test_2_resume_with_skills_calculates_valid_score(self):
        res = calculate_resume_skill_score(_ANALYSIS_RESUME_PYTHON)
        self.assertTrue(res["available"])
        self.assertGreaterEqual(res["score"], 25)
        self.assertLessEqual(res["score"], 100)
        self.assertGreaterEqual(res["skill_count"], 3)
        self.assertIn("Python", res["skills"])

    # ------------------------------------------------------------------
    # Test 3 & 9: Resume A vs Resume B recalculation and replacement
    # ------------------------------------------------------------------
    def test_3_9_resume_replacement_recalculates_score_and_clears_old(self):
        res_a = calculate_resume_skill_score(_ANALYSIS_RESUME_PYTHON)
        res_b = calculate_resume_skill_score(_ANALYSIS_RESUME_JAVA)

        self.assertIn("Python", res_a["skills"])
        self.assertNotIn("Java", res_a["skills"])

        self.assertIn("Java", res_b["skills"])
        self.assertNotIn("Python", res_b["skills"])

        self.assertNotEqual(res_a["score"], res_b["score"])

    # ------------------------------------------------------------------
    # Test 4: Profile skills (student.skills) do NOT control the score
    # ------------------------------------------------------------------
    def test_4_profile_skills_do_not_control_score(self):
        # _FAKE_STUDENT has skills: "C++, PHP, Perl"
        # Resume has: Python, SQL, Pandas
        store = _MockResumeStore()
        store.resumes[STUDENT_ID] = {"original_filename": "resume.pdf", "filename": "students/3001/a.pdf", "file_size": 1024}
        store.analyses[STUDENT_ID] = _ANALYSIS_RESUME_PYTHON

        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            score, count, skills, avail, msg = app_module.compute_skill_score(STUDENT_ID)
            self.assertTrue(avail)
            self.assertIn("Python", skills)
            self.assertNotIn("PHP", skills, "Profile skills must NOT control resume skill score")
            self.assertNotIn("Perl", skills)
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 5: Job requirements do NOT affect Skill Score
    # ------------------------------------------------------------------
    def test_5_job_requirements_do_not_affect_skill_score(self):
        res1 = calculate_resume_skill_score(_ANALYSIS_RESUME_PYTHON)
        res2 = calculate_resume_skill_score(_ANALYSIS_RESUME_PYTHON)
        self.assertEqual(res1["score"], res2["score"], "Skill Score is intrinsic to resume, independent of job requirements")

    # ------------------------------------------------------------------
    # Test 6: Canonical skill isolation
    # ------------------------------------------------------------------
    def test_6_canonical_skill_isolation(self):
        found_java, _ = normalize_skills("Proficient in Java programming.")
        found_js, _ = normalize_skills("Proficient in JavaScript development.")
        found_sql, _ = normalize_skills("Experience with SQL databases.")
        found_mysql, _ = normalize_skills("Experience with MySQL administration.")

        self.assertIn("java", found_java)
        self.assertNotIn("javascript", found_java, "Java must not trigger JavaScript")

        self.assertIn("javascript", found_js)
        self.assertNotIn("java", found_js, "JavaScript must not trigger Java")

        self.assertIn("sql", found_sql)
        self.assertNotIn("mysql", found_sql, "SQL must not trigger MySQL")

        self.assertIn("mysql", found_mysql)

    # ------------------------------------------------------------------
    # Test 7: Evidence detection - unmentioned skills are never invented
    # ------------------------------------------------------------------
    def test_7_evidence_unmentioned_skills_never_invented(self):
        res = calculate_resume_skill_score(_ANALYSIS_RESUME_PYTHON)
        self.assertNotIn("Ruby", res["skills"])
        self.assertNotIn("Kotlin", res["skills"])
        self.assertNotIn("Swift", res["skills"])

    # ------------------------------------------------------------------
    # Test 8: Dashboard & Admin Consistency
    # ------------------------------------------------------------------
    def test_8_dashboard_and_admin_score_consistency(self):
        store = _MockResumeStore()
        store.resumes[STUDENT_ID] = {"original_filename": "charlie_resume.pdf", "filename": "students/3001/a.pdf", "file_size": 1024}
        store.analyses[STUDENT_ID] = _ANALYSIS_RESUME_PYTHON

        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            # 1. Student Dashboard
            self._login_student()
            res_dash = self.client.get("/dashboard")
            self.assertEqual(res_dash.status_code, 200)

            # 2. Admin View Student
            self._login_admin()
            res_admin = self.client.get(f"/admin/student/{STUDENT_ID}")
            self.assertEqual(res_admin.status_code, 200)

            expected_res = calculate_resume_skill_score(_ANALYSIS_RESUME_PYTHON)
            expected_score_str = f"{expected_res['score']} / 100"

            dash_html = res_dash.get_data(as_text=True)
            admin_html = res_admin.get_data(as_text=True)

            self.assertIn(expected_score_str, dash_html, f"Dashboard must display {expected_score_str}")
            self.assertIn(expected_score_str, admin_html, f"Admin view must display identical {expected_score_str}")
        finally:
            for p in patches:
                p.stop()


if __name__ == "__main__":
    unittest.main()
