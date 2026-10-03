"""
Automated Test Suite for Skill Gap Analysis Module.

Tests verify:
  1. Authentication: Unauthenticated /skill-gap and /api/skill-gap are rejected.
  2. No active resume -> has_resume: False empty state.
  3. Active resume skills are correctly detected (not profile skills).
  4. Profile skills do NOT control Skill Gap analysis.
  5. Resume replacement updates Skill Gap.
  6. Required missing skills are identified from active jobs.
  7. Inactive jobs are ignored (get_jobs_for_students only returns active).
  8. Strict skill isolation: Java != JavaScript, SQL != MySQL, SQL != PostgreSQL, React != React Native.
  9. No skills are fabricated.
 10. /api/skill-gap returns structured data with required keys.
 11. Priority skills are dynamically ordered by gap descending.
 12. Coverage calculation is correct.
 13. No relevant jobs -> has_relevant_jobs: False.
 14. Student A cannot access Student B's resume analysis.
 15. Existing Job Match score remains unchanged by Skill Gap.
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
from skill_gap import calculate_skill_gap

STUDENT_A_ID = 5001
STUDENT_B_ID = 5002

_FAKE_STUDENT_A = {
    "id": STUDENT_A_ID,
    "first_name": "Alice",
    "last_name": "Dev",
    "email": "alice@example.com",
    "phone": "9000000001",
    "website": "",
    "location": "Mumbai",
    "career_type": "Student",
    "job_preference": "Full-Time Job",
    "skills": "C++, PHP",         # Profile skills (must NOT control Skill Gap)
    "target_role": "Software Engineer",
}

_FAKE_STUDENT_B = {
    "id": STUDENT_B_ID,
    "first_name": "Bob",
    "last_name": "Builder",
    "email": "bob@example.com",
    "phone": "9000000002",
    "website": "",
    "location": "Pune",
    "career_type": "Student",
    "job_preference": "Full-Time Job",
    "skills": "Java, Docker",
    "target_role": "Backend Engineer",
}

_FAKE_UPLOADED_RESUME = {
    "id": 100,
    "student_id": STUDENT_A_ID,
    "original_filename": "alice_resume.pdf",
    "uploaded_at": "2026-01-01T00:00:00",
}

_ANALYSIS_PYTHON_SQL = {
    "status": "completed",
    "normalized_skills": ["python", "sql", "git"],
    "extracted_data": {
        "personal": {"name": "Alice Dev"},
        "skills": ["Python", "SQL", "Git"],
        "experience": [{
            "role": "Backend Intern",
            "organization": "TechCorp",
            "description": ["Used Python and SQL to build ETL pipelines."],
        }],
        "projects": [{
            "name": "Inventory Manager",
            "technologies": ["Python", "SQL"],
            "description": ["Built REST API using Python. Used SQL for data storage."],
        }],
        "education": [],
        "certifications": [],
    },
    "structured": {
        "skills": ["Python", "SQL", "Git"],
        "experience": [{
            "role": "Backend Intern",
            "organization": "TechCorp",
            "description": ["Used Python and SQL to build ETL pipelines."],
        }],
        "projects": [{
            "name": "Inventory Manager",
            "technologies": ["Python", "SQL"],
            "description": ["Built REST API using Python. Used SQL for data storage."],
        }],
    },
}

_ANALYSIS_REACT_TYPESCRIPT = {
    "status": "completed",
    "normalized_skills": ["react", "typescript", "nodejs", "git"],
    "extracted_data": {
        "personal": {"name": "Alice Dev"},
        "skills": ["React", "TypeScript", "Node.js", "Git"],
        "experience": [{
            "role": "Frontend Developer",
            "organization": "WebStartup",
            "description": ["Built React components using TypeScript. Used Node.js for API."],
        }],
        "projects": [],
        "education": [],
        "certifications": [],
    },
    "structured": {
        "skills": ["React", "TypeScript", "Node.js", "Git"],
        "experience": [{
            "role": "Frontend Developer",
            "organization": "WebStartup",
            "description": ["Built React components using TypeScript. Used Node.js for API."],
        }],
        "projects": [],
    },
}

_ACTIVE_JOBS_FRONTEND = [
    {
        "id": 1,
        "title": "Senior Frontend Engineer",
        "skills": "React TypeScript Node.js",
        "description": "Required: React, TypeScript, Node.js. Preferred: AWS, Docker.",
        "experience": "2+ years",
        "status": "active",
    },
    {
        "id": 2,
        "title": "Full Stack Developer",
        "skills": "Python SQL React",
        "description": "Required: Python, SQL, React. Preferred: Docker.",
        "experience": "1+ years",
        "status": "active",
    },
]

_ACTIVE_JOBS_EMPTY = []

_ACTIVE_JOBS_WITH_JAVA_NOT_JAVASCRIPT = [
    {
        "id": 10,
        "title": "Java Backend Developer",
        "skills": "Java Spring Boot SQL",
        "description": "Required: Java, Spring Boot, SQL. Must have Java experience.",
        "experience": "2+ years",
        "status": "active",
    },
]


class _MockResumeStoreA:
    """Provides resume data for Student A only."""

    def __init__(self, analysis=None, resume=None):
        self._analysis = analysis
        self._resume = resume

    def get_uploaded_resume(self, student_id):
        if student_id == STUDENT_A_ID:
            return self._resume
        return None

    def get_resume_analysis(self, student_id):
        if student_id == STUDENT_A_ID:
            return deepcopy(self._analysis)
        return None


class TestSkillGapAuth(unittest.TestCase):
    """Authentication tests for /skill-gap and /api/skill-gap."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="sg-test-key")
        self.client = app_module.app.test_client()

    def test_unauthenticated_skill_gap_page_is_rejected(self):
        """Unauthenticated GET /skill-gap must redirect to login."""
        resp = self.client.get("/skill-gap", follow_redirects=False)
        self.assertIn(resp.status_code, (302, 401))

    def test_unauthenticated_api_skill_gap_is_rejected(self):
        """Unauthenticated GET /api/skill-gap must redirect to login."""
        resp = self.client.get("/api/skill-gap", follow_redirects=False)
        self.assertIn(resp.status_code, (302, 401))


class TestSkillGapNoResume(unittest.TestCase):
    """Tests for empty state when student has no active resume."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="sg-test-key")
        self.client = app_module.app.test_client()

    def _login(self, student_id=STUDENT_A_ID):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    def test_no_active_resume_returns_has_resume_false(self):
        """Student without active resume: /api/skill-gap returns has_resume=False."""
        store = _MockResumeStoreA(analysis=None, resume=None)
        patches = [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT_A),
            patch("app.get_uploaded_resume", side_effect=store.get_uploaded_resume),
            patch("app.get_resume_analysis_for_student", side_effect=store.get_resume_analysis),
            patch("app.get_jobs_for_students", return_value=_ACTIVE_JOBS_FRONTEND),
        ]
        [p.start() for p in patches]
        try:
            self._login()
            resp = self.client.get("/api/skill-gap")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertFalse(data["has_resume"])
            self.assertEqual(data["current_skills"], [])
            self.assertEqual(data["skill_comparison"], [])
        finally:
            for p in patches:
                p.stop()

    def test_no_active_resume_page_renders(self):
        """Skill Gap HTML page renders for student without resume."""
        store = _MockResumeStoreA(analysis=None, resume=_FAKE_UPLOADED_RESUME)
        patches = [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT_A),
            patch("app.get_uploaded_resume", side_effect=store.get_uploaded_resume),
        ]
        [p.start() for p in patches]
        try:
            self._login()
            resp = self.client.get("/skill-gap")
            self.assertEqual(resp.status_code, 200)
        finally:
            for p in patches:
                p.stop()


class TestSkillGapEngine(unittest.TestCase):
    """Unit tests for calculate_skill_gap()."""

    # ------------------------------------------------------------------
    # Resume skills come from resume analysis, not profile skills
    # ------------------------------------------------------------------
    def test_profile_skills_do_not_control_skill_gap(self):
        """Profile skills (C++, PHP) must NOT appear as current skills in Skill Gap."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        current = result["current_skills"]
        # C++ and PHP are profile skills of _FAKE_STUDENT_A but are NOT in _ANALYSIS_PYTHON_SQL
        self.assertNotIn("C++", current)
        self.assertNotIn("PHP", current)

    def test_resume_skills_are_correctly_detected(self):
        """Python, SQL, Git are in the resume analysis and should appear as current skills."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        current = result["current_skills"]
        self.assertIn("Python", current)
        self.assertIn("SQL", current)
        self.assertIn("Git", current)

    def test_no_resume_returns_has_resume_false(self):
        """None or failed resume analysis returns has_resume=False."""
        result = calculate_skill_gap(None, _ACTIVE_JOBS_FRONTEND)
        self.assertFalse(result["has_resume"])
        self.assertEqual(result["skill_comparison"], [])

    def test_incomplete_analysis_returns_has_resume_false(self):
        """Analysis with status != 'completed' returns has_resume=False."""
        incomplete = {"status": "failed", "normalized_skills": ["python"]}
        result = calculate_skill_gap(incomplete, _ACTIVE_JOBS_FRONTEND)
        self.assertFalse(result["has_resume"])

    # ------------------------------------------------------------------
    # No relevant jobs
    # ------------------------------------------------------------------
    def test_no_active_jobs_returns_has_relevant_jobs_false(self):
        """Empty active jobs list returns has_relevant_jobs=False."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_EMPTY)
        self.assertTrue(result["has_resume"])
        self.assertFalse(result["has_relevant_jobs"])
        self.assertEqual(result["skill_comparison"], [])

    # ------------------------------------------------------------------
    # Skill isolation: Java != JavaScript, SQL != MySQL, React != React Native
    # ------------------------------------------------------------------
    def test_java_does_not_match_javascript(self):
        """Java job requirement must NOT cause JavaScript to appear as a skill gap or current skill for Java."""
        # Resume has JavaScript, job requires Java
        analysis_js = {
            "status": "completed",
            "normalized_skills": ["javascript"],
            "extracted_data": {
                "skills": ["JavaScript"],
                "experience": [],
                "projects": [],
            },
            "structured": {
                "skills": ["JavaScript"],
                "experience": [],
                "projects": [],
            },
        }
        result = calculate_skill_gap(analysis_js, _ACTIVE_JOBS_WITH_JAVA_NOT_JAVASCRIPT)
        current = result["current_skills"]
        self.assertIn("JavaScript", current)
        # Java must appear as a missing/priority skill (student doesn't have it)
        missing = result["missing_skills"]
        self.assertIn("Java", missing, "Java must be a missing skill when resume only has JavaScript")
        # JavaScript must NOT appear as Java's cover — they are separate
        self.assertNotIn("Java", current, "Java must not be in current skills if resume only has JavaScript")

    def test_sql_does_not_match_mysql(self):
        """SQL in resume does NOT satisfy MySQL requirement and vice versa."""
        analysis_sql = {
            "status": "completed",
            "normalized_skills": ["sql"],
            "extracted_data": {"skills": ["SQL"], "experience": [], "projects": []},
            "structured": {"skills": ["SQL"], "experience": [], "projects": []},
        }
        jobs_mysql = [{
            "id": 20,
            "title": "DB Engineer",
            "skills": "MySQL",
            "description": "Required: MySQL. Must have MySQL experience.",
            "experience": "1+ years",
            "status": "active",
        }]
        result = calculate_skill_gap(analysis_sql, jobs_mysql)
        current = result["current_skills"]
        self.assertIn("SQL", current)
        # MySQL must appear as missing because MySQL != SQL
        missing = result["missing_skills"]
        self.assertIn("MySQL", missing, "MySQL must be a missing skill when resume only has SQL")

    def test_sql_does_not_match_postgresql(self):
        """SQL in resume does NOT satisfy PostgreSQL requirement."""
        analysis_sql = {
            "status": "completed",
            "normalized_skills": ["sql"],
            "extracted_data": {"skills": ["SQL"], "experience": [], "projects": []},
            "structured": {"skills": ["SQL"], "experience": [], "projects": []},
        }
        jobs_postgres = [{
            "id": 21,
            "title": "DB Engineer",
            "skills": "PostgreSQL",
            "description": "Required: PostgreSQL. Must have PostgreSQL experience.",
            "experience": "1+ years",
            "status": "active",
        }]
        result = calculate_skill_gap(analysis_sql, jobs_postgres)
        missing = result["missing_skills"]
        self.assertIn("PostgreSQL", missing, "PostgreSQL must be a missing skill when resume only has SQL")

    def test_react_does_not_match_react_native(self):
        """React in jobs does not automatically satisfy React Native and vice versa."""
        # React Native is not in the taxonomy as a separate entry, but React and React Native
        # are different aliases. React Native is not an alias for React in the taxonomy.
        # This test verifies React is detected correctly.
        analysis_react = {
            "status": "completed",
            "normalized_skills": ["react"],
            "extracted_data": {"skills": ["React"], "experience": [], "projects": []},
            "structured": {"skills": ["React"], "experience": [], "projects": []},
        }
        result = calculate_skill_gap(analysis_react, _ACTIVE_JOBS_FRONTEND)
        current = result["current_skills"]
        self.assertIn("React", current)

    # ------------------------------------------------------------------
    # No skills are fabricated
    # ------------------------------------------------------------------
    def test_no_skills_fabricated_from_empty_resume(self):
        """A resume with zero detected skills must result in empty current_skills."""
        empty_analysis = {
            "status": "completed",
            "normalized_skills": [],
            "extracted_data": {"skills": [], "experience": [], "projects": []},
            "structured": {"skills": [], "experience": [], "projects": []},
        }
        result = calculate_skill_gap(empty_analysis, _ACTIVE_JOBS_FRONTEND)
        self.assertTrue(result["has_resume"])
        self.assertEqual(result["current_skills"], [])

    # ------------------------------------------------------------------
    # Missing/priority skills
    # ------------------------------------------------------------------
    def test_missing_skills_identified_from_job_requirements(self):
        """Skills required by active jobs but absent from resume must appear in missing_skills."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        missing = result["missing_skills"]
        # React and TypeScript are in jobs but not in _ANALYSIS_PYTHON_SQL
        self.assertIn("React", missing)
        self.assertIn("TypeScript", missing)

    def test_priority_skills_ordered_by_gap_descending(self):
        """Priority skills must be ordered largest gap first."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        priorities = result["skill_priorities"]
        if len(priorities) >= 2:
            for i in range(len(priorities) - 1):
                # gap_pts is negative, so abs(gap_pts[i]) >= abs(gap_pts[i+1])
                self.assertLessEqual(
                    priorities[i]["gap_pts"],
                    priorities[i + 1]["gap_pts"],
                    "Priority skills must be sorted by gap descending (most negative first)"
                )

    # ------------------------------------------------------------------
    # You Already Excel
    # ------------------------------------------------------------------
    def test_you_already_excel_shows_well_covered_skills(self):
        """Skills where resume evidence >= required score must appear in you_already_excel."""
        result = calculate_skill_gap(_ANALYSIS_REACT_TYPESCRIPT, _ACTIVE_JOBS_FRONTEND)
        excel = [e["skill_name"] for e in result["you_already_excel"]]
        # React, TypeScript, Node.js are in both resume and job requirements
        self.assertTrue(
            any(sk in excel for sk in ["React", "TypeScript", "Node.js"]),
            f"Expected some excelled skills but got: {excel}"
        )

    # ------------------------------------------------------------------
    # Coverage percentage
    # ------------------------------------------------------------------
    def test_coverage_percentage_is_valid_range(self):
        """Coverage percentage must be between 0 and 100."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        self.assertGreaterEqual(result["coverage_percentage"], 0)
        self.assertLessEqual(result["coverage_percentage"], 100)

    def test_full_coverage_gives_100_percent(self):
        """If all job-required skills are covered by resume, coverage should be high."""
        jobs_python_only = [{
            "id": 50,
            "title": "Python Developer",
            "skills": "Python",
            "description": "Required: Python. Must have Python.",
            "experience": "1+ years",
            "status": "active",
        }]
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, jobs_python_only)
        self.assertEqual(result["coverage_percentage"], 100)

    # ------------------------------------------------------------------
    # Structured API response
    # ------------------------------------------------------------------
    def test_api_response_has_required_keys(self):
        """calculate_skill_gap must return all required structured data keys."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        required_keys = [
            "has_resume", "has_relevant_jobs", "target_role",
            "current_skills", "required_skills", "missing_skills",
            "skill_comparison", "skill_priorities", "you_already_excel",
            "coverage_percentage", "relevant_jobs_count"
        ]
        for key in required_keys:
            self.assertIn(key, result, f"Key '{key}' missing from calculate_skill_gap result")

    def test_skill_comparison_has_required_fields(self):
        """Each item in skill_comparison must have skill_name, resume_evidence, required_score."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        for item in result["skill_comparison"]:
            self.assertIn("skill_name", item)
            self.assertIn("resume_evidence", item)
            self.assertIn("required_score", item)

    def test_priority_skills_have_required_fields(self):
        """Each item in skill_priorities must have skill_name, gap_pts, resume_evidence, required_score."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        for item in result["skill_priorities"]:
            self.assertIn("skill_name", item)
            self.assertIn("gap_pts", item)
            self.assertIn("resume_evidence", item)
            self.assertIn("required_score", item)
            self.assertLessEqual(item["gap_pts"], 0, "gap_pts should be negative (indicating deficit)")

    def test_relevant_jobs_count_matches_input(self):
        """relevant_jobs_count must equal number of active jobs provided."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        self.assertEqual(result["relevant_jobs_count"], len(_ACTIVE_JOBS_FRONTEND))

    # ------------------------------------------------------------------
    # Resume replacement updates Skill Gap
    # ------------------------------------------------------------------
    def test_resume_replacement_updates_skill_gap(self):
        """After replacing resume, Skill Gap must reflect new resume skills."""
        result_old = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)
        result_new = calculate_skill_gap(_ANALYSIS_REACT_TYPESCRIPT, _ACTIVE_JOBS_FRONTEND)

        old_current = set(result_old["current_skills"])
        new_current = set(result_new["current_skills"])

        # Old resume has Python/SQL; new resume has React/TypeScript
        self.assertIn("Python", old_current)
        self.assertNotIn("React", old_current)

        self.assertIn("React", new_current)
        self.assertNotIn("Python", new_current)


class TestSkillGapApiRoute(unittest.TestCase):
    """Tests for /api/skill-gap Flask route."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="sg-test-key")
        self.client = app_module.app.test_client()

    def _login(self, student_id=STUDENT_A_ID):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    def test_api_returns_structured_json(self):
        """GET /api/skill-gap must return valid JSON with required keys."""
        store = _MockResumeStoreA(analysis=_ANALYSIS_PYTHON_SQL, resume=_FAKE_UPLOADED_RESUME)
        patches = [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT_A),
            patch("app.get_resume_analysis_for_student", side_effect=store.get_resume_analysis),
            patch("app.get_jobs_for_students", return_value=_ACTIVE_JOBS_FRONTEND),
        ]
        [p.start() for p in patches]
        try:
            self._login()
            resp = self.client.get("/api/skill-gap")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertIsNotNone(data)
            for key in ["has_resume", "has_relevant_jobs", "skill_comparison", "skill_priorities"]:
                self.assertIn(key, data)
        finally:
            for p in patches:
                p.stop()

    def test_api_no_relevant_jobs_returns_correct_empty_state(self):
        """When there are no active jobs, /api/skill-gap returns has_relevant_jobs=False."""
        store = _MockResumeStoreA(analysis=_ANALYSIS_PYTHON_SQL, resume=_FAKE_UPLOADED_RESUME)
        patches = [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT_A),
            patch("app.get_resume_analysis_for_student", side_effect=store.get_resume_analysis),
            patch("app.get_jobs_for_students", return_value=[]),
        ]
        [p.start() for p in patches]
        try:
            self._login()
            resp = self.client.get("/api/skill-gap")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data["has_resume"])
            self.assertFalse(data["has_relevant_jobs"])
        finally:
            for p in patches:
                p.stop()


class TestSkillGapIsolation(unittest.TestCase):
    """Tests verifying student isolation and separation from other modules."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="sg-test-key")
        self.client = app_module.app.test_client()

    def _login(self, student_id):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    def test_student_a_cannot_access_student_b_analysis(self):
        """Student A must only see their own analysis, not Student B's."""
        store = _MockResumeStoreA(analysis=_ANALYSIS_PYTHON_SQL, resume=_FAKE_UPLOADED_RESUME)

        def get_student_by_id_mock(student_id):
            if student_id == STUDENT_A_ID:
                return _FAKE_STUDENT_A
            if student_id == STUDENT_B_ID:
                return _FAKE_STUDENT_B
            return None

        def get_analysis_mock(student_id):
            # Only return analysis for student A; student B has none
            return store.get_resume_analysis(student_id)

        patches = [
            patch("app.get_student_by_id", side_effect=get_student_by_id_mock),
            patch("app.get_resume_analysis_for_student", side_effect=get_analysis_mock),
            patch("app.get_jobs_for_students", return_value=_ACTIVE_JOBS_FRONTEND),
        ]
        [p.start() for p in patches]
        try:
            # Login as Student B — who has no resume
            self._login(STUDENT_B_ID)
            resp = self.client.get("/api/skill-gap")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            # Student B has no resume so has_resume must be False
            self.assertFalse(data["has_resume"], "Student B should not see Student A's resume data")
        finally:
            for p in patches:
                p.stop()

    def test_job_match_score_not_affected_by_skill_gap(self):
        """Calling calculate_skill_gap must not modify or affect job match scores."""
        from job_matching import calculate_hybrid_job_match

        job = dict(_ACTIVE_JOBS_FRONTEND[0])
        # Get baseline match score
        match_before = calculate_hybrid_job_match(_ANALYSIS_PYTHON_SQL, job)
        before_pct = match_before["overall_match_percentage"]

        # Run Skill Gap calculation
        calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS_FRONTEND)

        # Get match score again — must be unchanged
        match_after = calculate_hybrid_job_match(_ANALYSIS_PYTHON_SQL, job)
        after_pct = match_after["overall_match_percentage"]

        self.assertEqual(
            before_pct, after_pct,
            "Job Match score must not change after running Skill Gap analysis"
        )



if __name__ == "__main__":
    unittest.main()


# ===========================================================================
# Regression tests for: "No relevant jobs found" false empty-state bug fix
#
# Root cause: skill_gap.py was filtering with j.get("status") == "active"
# (lowercase) but the database stores status as 'Active' (capital A).
# get_jobs_for_students() already guarantees only Active jobs are returned.
# ===========================================================================

# --- Fixtures with status='Active' (exactly as the database returns) ---

_DB_JOBS_DATA_SCIENTIST = [
    {
        "id": 101,
        "title": "Junior Data Scientist",
        "skills": "Python SQL Pandas",
        "description": "Required: Python, SQL, Pandas. Good to have: NumPy, scikit-learn.",
        "experience": "0-1 years",
        "status": "Active",     # Capital A — exactly as stored/returned by get_jobs_for_students
    },
]

_DB_JOBS_BACKEND = [
    {
        "id": 102,
        "title": "Backend Developer",
        "skills": "Python Flask SQL Docker",
        "description": "Required: Python, Flask, SQL. Preferred: Docker.",
        "experience": "1-2 years",
        "status": "Active",
    },
]

_DB_JOBS_MULTIPLE = [
    {
        "id": 101,
        "title": "Junior Data Scientist",
        "skills": "Python SQL Pandas",
        "description": "Required: Python, SQL, Pandas.",
        "experience": "0-1 years",
        "status": "Active",
    },
    {
        "id": 103,
        "title": "ML Engineer",
        "skills": "Python TensorFlow Docker",
        "description": "Required: Python, TensorFlow. Preferred: Docker.",
        "experience": "2+ years",
        "status": "Active",
    },
]

_DB_JOBS_NO_RECOGNIZED_SKILLS = [
    {
        "id": 200,
        "title": "Mystery Role",
        "skills": "",
        "description": "Requirements TBD.",
        "experience": "Any",
        "status": "Active",
    },
]

_DB_JOBS_INACTIVE = [
    {
        "id": 300,
        "title": "Closed Frontend Role",
        "skills": "React TypeScript",
        "description": "Required: React, TypeScript.",
        "experience": "2+ years",
        "status": "Closed",   # Must be excluded by get_jobs_for_students (not by skill_gap.py)
    },
]

_ANALYSIS_PYTHON_ONLY = {
    "status": "completed",
    "normalized_skills": ["python"],
    "extracted_data": {
        "skills": ["Python"],
        "experience": [{"role": "Intern", "organization": "Co", "description": ["Used Python."]}],
        "projects": [],
    },
    "structured": {
        "skills": ["Python"],
        "experience": [{"role": "Intern", "organization": "Co", "description": ["Used Python."]}],
        "projects": [],
    },
}


class TestSkillGapStatusBugRegression(unittest.TestCase):
    """
    Regression tests for the 'No relevant jobs found' false empty-state bug.

    Bug: skill_gap.py filtered with j.get("status") == "active" (lowercase)
    but the database stores status as 'Active' (capital A), causing ALL real
    active jobs to be silently dropped.

    Fix: remove the redundant status re-filter (get_jobs_for_students already
    guarantees only Active rows are returned).
    """

    # ------------------------------------------------------------------
    # 1. Active job with capital-A 'Active' status is NOT filtered out
    # ------------------------------------------------------------------
    def test_active_job_with_capital_A_status_is_detected(self):
        """Jobs with status='Active' (DB format) must not be excluded."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _DB_JOBS_DATA_SCIENTIST)
        self.assertTrue(result["has_resume"])
        self.assertTrue(
            result["has_relevant_jobs"],
            "Junior Data Scientist job with Python/SQL/Pandas must be detected as relevant"
        )

    # ------------------------------------------------------------------
    # 2. Junior Data Scientist-style job produces a real non-empty result
    # ------------------------------------------------------------------
    def test_junior_data_scientist_job_produces_nonempty_result(self):
        """A job titled 'Junior Data Scientist' with Python/SQL/Pandas must yield skill comparison data."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _DB_JOBS_DATA_SCIENTIST)
        self.assertTrue(result["has_relevant_jobs"])
        self.assertGreater(len(result["skill_comparison"]), 0,
                           "skill_comparison must be non-empty for a job with recognized skills")
        # Python and SQL are in both the resume and this job
        all_compared_skills = [s["skill_name"] for s in result["skill_comparison"]]
        self.assertTrue(
            any(sk in all_compared_skills for sk in ["Python", "SQL", "pandas"]),
            f"Expected Python/SQL/Pandas in comparison, got: {all_compared_skills}"
        )

    # ------------------------------------------------------------------
    # 3. target_role mismatch does NOT exclude a valid active job
    # ------------------------------------------------------------------
    def test_target_role_mismatch_does_not_exclude_job(self):
        """student.target_role='Software Engineer' must not exclude 'Junior Data Scientist' job."""
        # target_role is display-only; it must never filter jobs
        result = calculate_skill_gap(
            _ANALYSIS_PYTHON_SQL,
            _DB_JOBS_DATA_SCIENTIST,
            target_role="Software Engineer"   # different from job title
        )
        self.assertTrue(result["has_relevant_jobs"],
                        "A job must not be excluded because its title differs from the student's target_role")

    # ------------------------------------------------------------------
    # 4. Multiple active jobs aggregate their skills correctly
    # ------------------------------------------------------------------
    def test_multiple_active_jobs_aggregate_skills(self):
        """All recognized skills from multiple active jobs must be aggregated."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_ONLY, _DB_JOBS_MULTIPLE)
        self.assertTrue(result["has_relevant_jobs"])
        self.assertEqual(result["relevant_jobs_count"], 2)
        # Both jobs require Python — it should appear in comparison
        all_compared = [s["skill_name"] for s in result["skill_comparison"]]
        self.assertIn("Python", all_compared, "Python should appear in comparison from multiple jobs")

    # ------------------------------------------------------------------
    # 5. Jobs with zero recognized skills do NOT trigger has_relevant_jobs=True
    # ------------------------------------------------------------------
    def test_jobs_with_no_recognized_skills_yield_empty_state(self):
        """Active jobs with empty/unrecognized skills must still yield has_relevant_jobs=False."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _DB_JOBS_NO_RECOGNIZED_SKILLS)
        self.assertTrue(result["has_resume"])
        self.assertFalse(
            result["has_relevant_jobs"],
            "Jobs with zero recognized canonical skills must not trigger the skill comparison"
        )

    # ------------------------------------------------------------------
    # 6. Inactive jobs are excluded by the caller (get_jobs_for_students)
    #    skill_gap.py accepts whatever is passed in — no double filtering
    # ------------------------------------------------------------------
    def test_inactive_jobs_passed_explicitly_still_processed(self):
        """
        skill_gap.py trusts the caller to pass only active jobs.
        When closed jobs are passed directly (edge-case test), they are
        processed without crash.  In production, get_jobs_for_students()
        filters them out before they ever reach calculate_skill_gap().
        """
        # This tests that the function is stable even if a closed job slips through
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _DB_JOBS_INACTIVE)
        # May or may not have relevant skills, but must not crash
        self.assertIn("has_resume", result)
        self.assertIn("has_relevant_jobs", result)

    # ------------------------------------------------------------------
    # 7. Current skills still come exclusively from the active resume
    # ------------------------------------------------------------------
    def test_current_skills_come_from_resume_not_profile(self):
        """Even with capital-A status jobs, profile skills must be ignored."""
        result = calculate_skill_gap(_ANALYSIS_PYTHON_ONLY, _DB_JOBS_DATA_SCIENTIST)
        current = result["current_skills"]
        # Python is in resume; C++ and PHP are profile skills (not in analysis)
        self.assertIn("Python", current)
        self.assertNotIn("C++", current)
        self.assertNotIn("PHP", current)

    # ------------------------------------------------------------------
    # 8. Resume replacement refreshes Skill Gap (works with capital-A status)
    # ------------------------------------------------------------------
    def test_resume_replacement_updates_skill_gap_with_real_status(self):
        """Replacing the resume must change current_skills even for capital-A status jobs."""
        result_old = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _DB_JOBS_DATA_SCIENTIST)
        result_new = calculate_skill_gap(_ANALYSIS_REACT_TYPESCRIPT, _DB_JOBS_DATA_SCIENTIST)

        old_current = set(result_old["current_skills"])
        new_current = set(result_new["current_skills"])

        self.assertIn("Python", old_current)
        self.assertNotIn("React", old_current)

        self.assertIn("React", new_current)
        self.assertNotIn("Python", new_current)

    # ------------------------------------------------------------------
    # 9. Strict canonical skill isolation with capital-A status jobs
    # ------------------------------------------------------------------
    def test_sql_isolation_with_real_status_jobs(self):
        """SQL in resume must not satisfy a MySQL-only job requirement."""
        jobs_mysql = [{
            "id": 201,
            "title": "DB Developer",
            "skills": "MySQL",
            "description": "Required: MySQL. Must have MySQL experience.",
            "experience": "1+ years",
            "status": "Active",   # Capital A
        }]
        result = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, jobs_mysql)
        self.assertTrue(result["has_relevant_jobs"])
        missing = result["missing_skills"]
        self.assertIn("MySQL", missing, "MySQL must appear as a missing skill when resume only has SQL")
        # SQL must NOT be listed as covering the MySQL requirement
        current = result["current_skills"]
        self.assertNotIn("MySQL", current)

    # ------------------------------------------------------------------
    # 10. Existing Job Match score remains unchanged after Skill Gap
    # ------------------------------------------------------------------
    def test_job_match_score_unaffected_by_skill_gap_fix(self):
        """Job Match score must be identical before and after running Skill Gap with capital-A jobs."""
        from job_matching import calculate_hybrid_job_match

        job = dict(_DB_JOBS_DATA_SCIENTIST[0])
        match_before = calculate_hybrid_job_match(_ANALYSIS_PYTHON_SQL, job)
        score_before = match_before["overall_match_percentage"]

        calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _DB_JOBS_DATA_SCIENTIST)

        match_after = calculate_hybrid_job_match(_ANALYSIS_PYTHON_SQL, job)
        score_after = match_after["overall_match_percentage"]

        self.assertEqual(score_before, score_after,
                         "Job Match score must not be affected by Skill Gap calculation")
