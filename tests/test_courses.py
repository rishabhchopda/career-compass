"""
Automated Test Suite for Courses Module.

Tests verify:
  1. Unauthenticated /courses access is rejected.
  2. Unauthenticated /api/courses access is rejected.
  3. Student with no active resume returns has_resume=False.
  4. Student with active resume and skill gaps calculates recommendations.
  5. Skill Gap integration consumes calculate_skill_gap output.
  6. Priority skills correctly influence course relevance score.
  7. Missing skills receive higher recommendation priority than excel skills.
  8. Already-excelled skills do not incorrectly dominate recommendations.
  9. Courses are sorted by relevance descending.
 10. Course relevance calculation is deterministic.
 11. Student A cannot access Student B's data.
 12. Resume replacement refreshes course recommendations.
 13. Empty course catalog produces correct empty state.
 14. Existing Skill Gap calculations remain unchanged.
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
from course_recommendation import (
    calculate_course_relevance,
    recommend_courses_for_student,
    COURSE_CATALOG,
)
from skill_gap import calculate_skill_gap

STUDENT_A_ID = 6001
STUDENT_B_ID = 6002

_FAKE_STUDENT_A = {
    "id": STUDENT_A_ID,
    "first_name": "Alice",
    "last_name": "Dev",
    "email": "alice_courses@example.com",
    "skills": "C++, PHP",
    "target_role": "Software Engineer",
}

_FAKE_STUDENT_B = {
    "id": STUDENT_B_ID,
    "first_name": "Bob",
    "last_name": "Builder",
    "email": "bob_courses@example.com",
    "skills": "Java, Docker",
    "target_role": "Backend Engineer",
}

_ANALYSIS_PYTHON_SQL = {
    "status": "completed",
    "normalized_skills": ["python", "sql"],
    "extracted_data": {
        "skills": ["Python", "SQL"],
        "experience": [{"role": "Intern", "organization": "Co", "description": ["Used Python and SQL"]}],
        "projects": [],
    },
    "structured": {
        "skills": ["Python", "SQL"],
        "experience": [{"role": "Intern", "organization": "Co", "description": ["Used Python and SQL"]}],
        "projects": [],
    },
}

_ANALYSIS_REACT_TS = {
    "status": "completed",
    "normalized_skills": ["react", "typescript"],
    "extracted_data": {
        "skills": ["React", "TypeScript"],
        "experience": [{"role": "Frontend", "organization": "Co", "description": ["Built React and TypeScript UI"]}],
        "projects": [],
    },
    "structured": {
        "skills": ["React", "TypeScript"],
        "experience": [{"role": "Frontend", "organization": "Co", "description": ["Built React and TypeScript UI"]}],
        "projects": [],
    },
}

_ACTIVE_JOBS = [
    {
        "id": 1,
        "title": "Senior Frontend Engineer",
        "skills": "React TypeScript Node.js",
        "description": "Required: React, TypeScript, Node.js. Preferred: Docker.",
        "experience": "2+ years",
        "status": "Active",
    },
    {
        "id": 2,
        "title": "Full Stack Developer",
        "skills": "Python SQL React",
        "description": "Required: Python, SQL, React.",
        "experience": "1+ years",
        "status": "Active",
    },
]

# Sample Test Courses Fixture
_TEST_COURSES = [
    {
        "id": "c1",
        "title": "Complete TypeScript & Node.js Masterclass",
        "platform": "Udemy",
        "duration": "24h",
        "rating": 4.8,
        "learner_count": "48K",
        "difficulty": "Intermediate",
        "price": "₹499",
        "skills": ["TypeScript", "Node.js"],
        "url": "https://example.com/c1",
    },
    {
        "id": "c2",
        "title": "Python & SQL Database Fundamentals",
        "platform": "Coursera",
        "duration": "15h",
        "rating": 4.6,
        "learner_count": "30K",
        "difficulty": "Beginner",
        "price": "Free",
        "skills": ["Python", "SQL"],
        "url": "https://example.com/c2",
    },
    {
        "id": "c3",
        "title": "Docker Containerization Bootcamp",
        "platform": "Pluralsight",
        "duration": "10h",
        "rating": 4.7,
        "learner_count": "15K",
        "difficulty": "Intermediate",
        "price": "₹799",
        "skills": ["Docker"],
        "url": "https://example.com/c3",
    },
]


class TestCoursesAuth(unittest.TestCase):
    """Authentication tests for /courses and /api/courses."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="courses-test-key")
        self.client = app_module.app.test_client()

    def test_unauthenticated_courses_page_is_rejected(self):
        """Unauthenticated GET /courses redirects to login."""
        resp = self.client.get("/courses", follow_redirects=False)
        self.assertIn(resp.status_code, (302, 401))

    def test_unauthenticated_api_courses_is_rejected(self):
        """Unauthenticated GET /api/courses redirects to login."""
        resp = self.client.get("/api/courses", follow_redirects=False)
        self.assertIn(resp.status_code, (302, 401))


class TestCoursesNoResume(unittest.TestCase):
    """Empty state tests when student has no active resume."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="courses-test-key")
        self.client = app_module.app.test_client()

    def _login(self, student_id=STUDENT_A_ID):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    def test_no_resume_returns_has_resume_false(self):
        """Student without active resume returns has_resume=False."""
        patches = [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT_A),
            patch("app.get_uploaded_resume", return_value=None),
            patch("app.get_resume_analysis_for_student", return_value=None),
            patch("app.get_jobs_for_students", return_value=_ACTIVE_JOBS),
        ]
        [p.start() for p in patches]
        try:
            self._login()
            resp = self.client.get("/api/courses")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertFalse(data["has_resume"])
            self.assertEqual(data["courses"], [])
        finally:
            for p in patches:
                p.stop()

    def test_courses_page_renders_for_logged_in_student(self):
        """GET /courses page renders HTTP 200."""
        patches = [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT_A),
            patch("app.get_uploaded_resume", return_value=None),
        ]
        [p.start() for p in patches]
        try:
            self._login()
            resp = self.client.get("/courses")
            self.assertEqual(resp.status_code, 200)
        finally:
            for p in patches:
                p.stop()


class TestCourseRecommendationLogic(unittest.TestCase):
    """Unit tests for calculate_course_relevance and recommend_courses_for_student."""

    def test_empty_catalog_returns_empty_courses(self):
        """When course catalog is empty, returns has_skill_gap=True but empty courses array."""
        skill_gap = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        res = recommend_courses_for_student(skill_gap, catalog=[])
        self.assertTrue(res["has_resume"])
        self.assertTrue(res["has_skill_gap"])
        self.assertEqual(res["courses"], [])

    def test_priority_skills_receive_higher_relevance(self):
        """
        Student with Python/SQL resume needs React/TypeScript/Node.js.
        Course c1 (TypeScript/Node.js) must score higher than course c2 (Python/SQL).
        """
        skill_gap = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        res = recommend_courses_for_student(skill_gap, catalog=_TEST_COURSES)
        courses = res["courses"]
        self.assertGreater(len(courses), 0)

        # First course in sorted output should address high-priority gaps (TypeScript/Node.js)
        top_course = courses[0]
        self.assertEqual(top_course["id"], "c1")
        self.assertGreater(top_course["relevance_score"], 0)

    def test_already_excelled_skills_do_not_dominate_recommendations(self):
        """
        Course c2 teaches Python & SQL — skills the student ALREADY excels in.
        Its relevance score must be lower than course c1 (TypeScript & Node.js).
        """
        skill_gap = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        score_c1 = calculate_course_relevance(_TEST_COURSES[0], skill_gap) # TypeScript & Node.js
        score_c2 = calculate_course_relevance(_TEST_COURSES[1], skill_gap) # Python & SQL (Excelled)

        self.assertGreater(score_c1, score_c2,
                           "Course addressing missing skills must score higher than course for excelled skills")

    def test_courses_are_sorted_by_relevance_descending(self):
        """recommend_courses_for_student returns courses ordered by relevance_score descending."""
        skill_gap = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        res = recommend_courses_for_student(skill_gap, catalog=_TEST_COURSES)
        scores = [c["relevance_score"] for c in res["courses"]]

        for i in range(len(scores) - 1):
            self.assertGreaterEqual(
                scores[i], scores[i + 1],
                "Courses must be sorted by relevance_score descending"
            )

    def test_relevance_calculation_is_deterministic(self):
        """Multiple runs with identical inputs produce identical scores."""
        skill_gap = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        score1 = calculate_course_relevance(_TEST_COURSES[0], skill_gap)
        score2 = calculate_course_relevance(_TEST_COURSES[0], skill_gap)
        self.assertEqual(score1, score2, "Course relevance calculation must be deterministic")

    def test_resume_replacement_refreshes_course_recommendations(self):
        """
        When student replaces Python/SQL resume with React/TypeScript resume,
        recommendation order changes (c2/c3 become higher priority than c1).
        """
        skill_gap_old = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        skill_gap_new = calculate_skill_gap(_ANALYSIS_REACT_TS, _ACTIVE_JOBS)

        res_old = recommend_courses_for_student(skill_gap_old, catalog=_TEST_COURSES)
        res_new = recommend_courses_for_student(skill_gap_new, catalog=_TEST_COURSES)

        top_old = res_old["courses"][0]["id"]
        # Old student needed TypeScript/Node.js -> c1 top
        self.assertEqual(top_old, "c1")

        # New student has React/TypeScript, needs Node.js / Docker / SQL -> different top recommendation or lower score for c1
        score_c1_old = calculate_course_relevance(_TEST_COURSES[0], skill_gap_old)
        score_c1_new = calculate_course_relevance(_TEST_COURSES[0], skill_gap_new)
        self.assertNotEqual(score_c1_old, score_c1_new, "Score for course 1 must update on resume replacement")

    def test_existing_skill_gap_unaffected_by_courses(self):
        """Calling recommend_courses_for_student does not mutate the Skill Gap analysis dict."""
        skill_gap = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        gap_before = deepcopy(skill_gap)

        recommend_courses_for_student(skill_gap, catalog=_TEST_COURSES)

        self.assertEqual(skill_gap, gap_before, "Skill Gap analysis must remain unmodified")


class TestCoursesIsolation(unittest.TestCase):
    """Tests for student isolation in /api/courses."""

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="courses-test-key")
        self.client = app_module.app.test_client()

    def _login(self, student_id):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    def test_student_a_cannot_access_student_b_data(self):
        """Student A sees their own course recommendations, not Student B's."""
        def get_student_mock(sid):
            if sid == STUDENT_A_ID:
                return _FAKE_STUDENT_A
            if sid == STUDENT_B_ID:
                return _FAKE_STUDENT_B
            return None

        def get_analysis_mock(sid):
            if sid == STUDENT_A_ID:
                return _ANALYSIS_PYTHON_SQL
            return None  # Student B has no resume

        patches = [
            patch("app.get_student_by_id", side_effect=get_student_mock),
            patch("app.get_resume_analysis_for_student", side_effect=get_analysis_mock),
            patch("app.get_jobs_for_students", return_value=_ACTIVE_JOBS),
            patch("app.get_all_courses", return_value=_TEST_COURSES),
        ]
        [p.start() for p in patches]
        try:
            # Login as Student B (no resume)
            self._login(STUDENT_B_ID)
            resp = self.client.get("/api/courses")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertFalse(data["has_resume"], "Student B must not see Student A's resume data")

            # Login as Student A (has resume)
            self._login(STUDENT_A_ID)
            resp_a = self.client.get("/api/courses")
            self.assertEqual(resp_a.status_code, 200)
            data_a = resp_a.get_json()
            self.assertTrue(data_a["has_resume"], "Student A should see their own resume course recommendations")
        finally:
            for p in patches:
                p.stop()


class TestProductionCourseCatalog(unittest.TestCase):
    """Integrity and recommendation tests for the 14 production course catalog entries."""

    def test_exactly_14_production_courses_exist(self):
        """COURSE_CATALOG must contain exactly 14 verified course records."""
        self.assertEqual(len(COURSE_CATALOG), 14, "COURSE_CATALOG must contain exactly 14 items")

    def test_all_course_ids_are_unique(self):
        """Every course in COURSE_CATALOG must have a unique ID."""
        ids = [c["id"] for c in COURSE_CATALOG]
        self.assertEqual(len(ids), len(set(ids)), "All course IDs must be unique")

    def test_course_metadata_integrity(self):
        """Every course must have title, platform, official URL, and non-empty skills."""
        for c in COURSE_CATALOG:
            self.assertTrue(c.get("id"), f"Course missing id: {c}")
            self.assertTrue(c.get("title"), f"Course missing title: {c['id']}")
            self.assertTrue(c.get("platform"), f"Course missing platform: {c['id']}")
            url = c.get("url", "")
            self.assertTrue(url.startswith("http://") or url.startswith("https://"),
                            f"Course {c['id']} has invalid URL: {url}")
            self.assertTrue(len(c.get("skills", [])) > 0, f"Course {c['id']} has no skills")
            # Verify official domain
            self.assertTrue(
                any(domain in url for domain in ["theforage.com", "learn.microsoft.com", "aws.amazon.com"]),
                f"Course {c['id']} URL not on official domain: {url}"
            )

    def test_recommendation_with_production_catalog(self):
        """Recommendation engine uses production COURSE_CATALOG and orders by relevance."""
        skill_gap = calculate_skill_gap(_ANALYSIS_PYTHON_SQL, _ACTIVE_JOBS)
        res = recommend_courses_for_student(skill_gap, catalog=COURSE_CATALOG)
        self.assertTrue(res["has_resume"])
        self.assertTrue(res["has_skill_gap"])
        self.assertEqual(len(res["courses"]), 14)

        # Check sorting
        scores = [c["relevance_score"] for c in res["courses"]]
        for i in range(len(scores) - 1):
            self.assertGreaterEqual(scores[i], scores[i + 1])


if __name__ == "__main__":
    unittest.main()

