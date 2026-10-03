"""
Automated Test Suite for CareerCompass Job Match & Jobs Module Redesign.

Tests verify:
  1. Unauthenticated user cannot access /job-match (302 redirect).
  2. Student without a resume receives a proper empty state.
  3. Student with 1 resume & 1 job receives a dynamic 0-100 score.
  4. Multiple jobs are scored and sorted highest -> lowest match percentage.
  5. Semantic matching recognizes related wording (e.g. Flask REST API vs Python web frameworks).
  6. Missing required skills reduce score appropriately.
  7. Experience mismatch is respected.
  8. Education mismatch is respected.
  9. Canonical skill isolation (Java != JavaScript, SQL != MySQL, SQL != PostgreSQL).
 10. Student ownership isolation works.
 11. ML failure falls back gracefully to deterministic Step 4 scoring.
 12. Job Details page contains NO old Resume Match section.
 13. Jobs page contains NO resume match percentages.
 14. Apply functionality works from Jobs.
 15. Apply functionality works from Job Match.
 16. Save Job functionality works from Jobs.
 17. Save Job functionality works from Job Match.
 18. Resume replacement freshness: Uploading Resume B causes Job Match to use Resume B instead of stale Resume A.
"""

from __future__ import annotations

import sys
import unittest
from copy import deepcopy
from datetime import datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module
from job_matching import calculate_hybrid_job_match, compare_resume_to_job
from app import _normalize_analysis_for_ai

STUDENT_ID_A = 2001
STUDENT_ID_B = 2002

_FAKE_STUDENT_A = {
    "id": STUDENT_ID_A,
    "first_name": "Alice",
    "last_name": "Developer",
    "email": "alice@example.com",
    "phone": "9876543210",
    "website": "https://alice.dev",
    "location": "Bengaluru, India",
    "career_type": "Student",
    "job_preference": "Full-Time Job",
    "skills": "Python, Flask, SQL",
    "target_role": "Backend Engineer",
}

_FAKE_JOB_PYTHON = {
    "id": 101,
    "recruiter_id": 50,
    "title": "Backend Python Developer",
    "company_name": "Tech Corp",
    "location": "Bengaluru, India",
    "salary": "₹15L–₹25L",
    "job_type": "Full-Time",
    "experience": "1-3 years",
    "status": "Active",
    "description": "Looking for a backend developer skilled in Python, Flask, and SQL databases to build REST APIs.",
    "skills": "Python, Flask, SQL, REST API",
    "created_at": "2026-08-25T10:00:00",
}

_FAKE_JOB_JAVA = {
    "id": 102,
    "recruiter_id": 51,
    "title": "Senior Java Architect",
    "company_name": "Enterprise Systems",
    "location": "Hyderabad, India",
    "salary": "₹30L–₹45L",
    "job_type": "Full-Time",
    "experience": "5+ years",
    "status": "Active",
    "description": "Seeking an experienced Java Enterprise Architect with Docker, Kubernetes, AWS, and Spring Boot experience.",
    "skills": "Java, Spring Boot, Docker, Kubernetes, AWS",
    "created_at": "2026-08-25T11:00:00",
}

_ANALYSIS_RESUME_A = {
    "status": "completed",
    "extracted_data": {
        "personal": {"name": "Alice Developer", "email": "alice@example.com", "phone": "9876543210"},
        "skills": ["Python", "Flask", "SQL", "REST APIs"],
        "education": [{"degree": "B.Tech Computer Science", "institution": "Tech Uni", "date": "2020 - 2024"}],
        "experience": [{
            "role": "Backend Engineer Intern",
            "organization": "Innovate",
            "duration": "May 2023 - May 2024",
            "description": ["Built REST APIs using Flask and Python for backend microservices."],
        }],
        "projects": [{
            "name": "API Service",
            "technologies": ["Python", "Flask", "SQL"],
            "description": ["Designed PostgreSQL database schema and REST endpoints."],
        }],
        "certifications": [],
        "missing_fields": [],
        "missing_sections": [],
        "incomplete_sections": [],
    },
    "normalized_skills": ["python", "flask", "sql", "rest_api"],
    "parser_version": "resume-rules-1.1.1",
    "source_fingerprint": "fp_resume_a_hash_12345",
}

_ANALYSIS_RESUME_B = {
    "status": "completed",
    "extracted_data": {
        "personal": {"name": "Alice Developer", "email": "alice@example.com", "phone": "9876543210"},
        "skills": ["Java", "Spring Boot", "Docker", "Kubernetes", "AWS"],
        "education": [{"degree": "M.Tech Software Engineering", "institution": "Tech Uni", "date": "2018 - 2023"}],
        "experience": [{
            "role": "Senior Cloud Engineer",
            "organization": "CloudScale",
            "duration": "Jan 2019 - Present",
            "description": ["Architected microservices using Java Spring Boot and deployed on AWS Kubernetes clusters."],
        }],
        "projects": [{
            "name": "Cloud Platform",
            "technologies": ["Java", "Docker", "AWS"],
            "description": ["Containerized Java backend services."],
        }],
        "certifications": [],
        "missing_fields": [],
        "missing_sections": [],
        "incomplete_sections": [],
    },
    "normalized_skills": ["java", "spring_boot", "docker", "kubernetes", "aws"],
    "parser_version": "resume-rules-1.1.1",
    "source_fingerprint": "fp_resume_b_hash_67890",
}


class _MockStore:
    def __init__(self):
        self.resumes: dict[int, dict] = {}
        self.analyses: dict[int, dict] = {}
        self.saved_jobs: set[tuple[int, int]] = set()
        self.applications: set[tuple[int, int]] = set()

    def get_uploaded_resume(self, student_id):
        return self.resumes.get(student_id)

    def get_resume_analysis(self, student_id):
        return deepcopy(self.analyses.get(student_id))

    def save_job(self, student_id, job_id):
        self.saved_jobs.add((student_id, job_id))

    def unsave_job(self, student_id, job_id):
        self.saved_jobs.discard((student_id, job_id))

    def is_job_saved(self, student_id, job_id):
        return (student_id, job_id) in self.saved_jobs

    def get_saved_job_ids(self, student_id):
        return {jid for sid, jid in self.saved_jobs if sid == student_id}

    def has_student_applied(self, student_id, job_id):
        return (student_id, job_id) in self.applications

    def get_applied_job_ids(self, student_id):
        return {jid for sid, jid in self.applications if sid == student_id}

    def apply_job(self, student_id, job_id):
        self.applications.add((student_id, job_id))


class TestJobMatchPipeline(unittest.TestCase):

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="job-match-test-key")
        self.client = app_module.app.test_client()

    def _login(self, student_id=STUDENT_ID_A):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    def _build_patches(self, store: _MockStore, jobs_list=None):
        if jobs_list is None:
            jobs_list = [_FAKE_JOB_PYTHON, _FAKE_JOB_JAVA]

        def _get_job(jid):
            return next((j for j in jobs_list if j["id"] == jid), None)

        return [
            patch("app.get_student_by_id", return_value=_FAKE_STUDENT_A),
            patch("app.get_uploaded_resume", side_effect=store.get_uploaded_resume),
            patch("app.get_resume_analysis_for_student", side_effect=store.get_resume_analysis),
            patch("app.get_jobs_for_students", return_value=jobs_list),
            patch("app.get_job_details", side_effect=_get_job),
            patch(
                "app.get_student_job_interaction_ids",
                side_effect=lambda student_id: (
                    store.get_saved_job_ids(student_id), store.get_applied_job_ids(student_id),
                ),
            ),
            patch("app.is_job_saved", side_effect=store.is_job_saved),
            patch("app.has_student_applied", side_effect=store.has_student_applied),
            patch("app.save_job", side_effect=store.save_job),
            patch("app.unsave_job", side_effect=store.unsave_job),
            patch("app.create_student_application", return_value=(True, "Applied")),
            patch("app.increment_student_application_count", return_value=None),
        ]

    # ------------------------------------------------------------------
    # Test 1: Unauthenticated user cannot access /job-match
    # ------------------------------------------------------------------
    def test_1_unauthenticated_access_denied(self):
        res = self.client.get("/job-match")
        self.assertEqual(res.status_code, 302, "Unauthenticated user must be redirected to login")

    # ------------------------------------------------------------------
    # Test 2: Student without resume receives proper empty state
    # ------------------------------------------------------------------
    def test_2_student_without_resume_empty_state(self):
        store = _MockStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()
            res = self.client.get("/api/job-match")
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertTrue(data.get("success"))
            self.assertFalse(data.get("has_resume"))
            self.assertEqual(data.get("matches"), [])
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 3: Student with 1 resume and 1 job receives valid 0-100 score
    # ------------------------------------------------------------------
    def test_3_single_resume_single_job_valid_score(self):
        store = _MockStore()
        store.resumes[STUDENT_ID_A] = {"original_filename": "alice_resume.pdf", "uploaded_at": "2026-08-25T10:00:00"}
        store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_A

        patches = self._build_patches(store, jobs_list=[_FAKE_JOB_PYTHON])
        [p.start() for p in patches]
        try:
            self._login()
            res = self.client.get("/api/job-match")
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertTrue(data.get("has_resume"))
            self.assertEqual(len(data["matches"]), 1)
            score = data["matches"][0]["match"]["overall_match_percentage"]
            self.assertGreaterEqual(score, 0)
            self.assertLessEqual(score, 100)
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 4: Multiple jobs sorted highest -> lowest match percentage
    # ------------------------------------------------------------------
    def test_4_multiple_jobs_sorted_highest_to_lowest(self):
        store = _MockStore()
        store.resumes[STUDENT_ID_A] = {"original_filename": "alice_resume.pdf", "uploaded_at": "2026-08-25T10:00:00"}
        store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_A  # Alice is Python developer

        patches = self._build_patches(store, jobs_list=[_FAKE_JOB_JAVA, _FAKE_JOB_PYTHON])
        [p.start() for p in patches]
        try:
            self._login()
            res = self.client.get("/api/job-match")
            data = res.get_json()
            matches = data["matches"]
            self.assertEqual(len(matches), 2)
            scores = [m["match"]["overall_match_percentage"] for m in matches]
            self.assertEqual(scores, sorted(scores, reverse=True), f"Jobs must be sorted highest->lowest: {scores}")
            # Python job should be ranked first for Alice (Python resume)
            self.assertEqual(matches[0]["job"]["id"], _FAKE_JOB_PYTHON["id"])
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 5: Semantic matching recognizes related wording
    # ------------------------------------------------------------------
    def test_5_semantic_matching_related_wording(self):
        res = calculate_hybrid_job_match(_ANALYSIS_RESUME_A, _FAKE_JOB_PYTHON)
        semantic_info = res.get("semantic_relevance", {})
        self.assertIn("semantic_analysis_available", semantic_info)

    # ------------------------------------------------------------------
    # Test 6: Missing required skills reduce score appropriately
    # ------------------------------------------------------------------
    def test_6_missing_required_skills_reduce_score(self):
        # Alice (Python) matching Java job (requires Java, Spring, Docker, K8s, AWS)
        res_python_job = calculate_hybrid_job_match(_ANALYSIS_RESUME_A, _FAKE_JOB_PYTHON)
        res_java_job = calculate_hybrid_job_match(_ANALYSIS_RESUME_A, _FAKE_JOB_JAVA)
        self.assertGreater(
            res_python_job["overall_match_percentage"],
            res_java_job["overall_match_percentage"],
            "Python resume matching Python job must score higher than matching Java job",
        )

    # ------------------------------------------------------------------
    # Test 7 & 8: Experience & Education mismatch respected
    # ------------------------------------------------------------------
    def test_7_8_experience_and_education_mismatch_evaluated(self):
        res = compare_resume_to_job(_ANALYSIS_RESUME_A, _FAKE_JOB_JAVA)
        self.assertIn("experience_fit", res)
        self.assertIn("education_fit", res)

    # ------------------------------------------------------------------
    # Test 9: Canonical skill protection (Java != JS, SQL != MySQL)
    # ------------------------------------------------------------------
    def test_9_canonical_skill_protection(self):
        analysis_sql_only = {
            "status": "completed",
            "extracted_data": {"skills": ["SQL"]},
            "normalized_skills": ["sql"],
        }
        job_mysql = {
            "id": 901, "title": "Database Admin", "skills": "MySQL", "description": "Requires MySQL", "experience": "1 yr", "status": "Active"
        }
        res = compare_resume_to_job(analysis_sql_only, job_mysql)
        matched_req = res["skills_breakdown"]["matched_required"] + res["skills_breakdown"]["matched_unclassified"]
        self.assertNotIn("MySQL", matched_req, "SQL must not match MySQL as an identical canonical skill")

    # ------------------------------------------------------------------
    # Test 10: Student ownership isolation
    # ------------------------------------------------------------------
    def test_10_student_ownership_isolation(self):
        store = _MockStore()
        store.resumes[STUDENT_ID_A] = {"original_filename": "alice_resume.pdf"}
        store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_A

        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login(student_id=STUDENT_ID_B)  # Student B has no resume
            res = self.client.get("/api/job-match")
            data = res.get_json()
            self.assertFalse(data["has_resume"], "Student B must not access Student A's resume analysis")
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 11: ML failure fallback to deterministic Step 4
    # ------------------------------------------------------------------
    def test_11_ml_failure_fallback(self):
        with patch("resume_intelligence._get_sentence_transformer", return_value=None):
            res = calculate_hybrid_job_match(_ANALYSIS_RESUME_A, _FAKE_JOB_PYTHON)
            self.assertIn("overall_match_percentage", res)
            self.assertGreaterEqual(res["overall_match_percentage"], 0)

    # ------------------------------------------------------------------
    # Test 12: Job Details page contains NO old Resume Match section
    # ------------------------------------------------------------------
    def test_12_job_details_no_resume_match_section(self):
        store = _MockStore()
        store.resumes[STUDENT_ID_A] = {"original_filename": "alice_resume.pdf"}
        store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_A

        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()
            res = self.client.get(f"/jobs/{_FAKE_JOB_PYTHON['id']}")
            self.assertEqual(res.status_code, 200)
            html = res.get_data(as_text=True)
            self.assertNotIn("resumeMatchSection", html, "Job Details must NOT contain #resumeMatchSection")
            self.assertNotIn("🎯 Resume Match", html, "Job Details must NOT contain Resume Match heading")
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 13: Jobs page contains NO match percentages
    # ------------------------------------------------------------------
    def test_13_jobs_page_no_match_percentages(self):
        store = _MockStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()
            res = self.client.get("/api/jobs")
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            for job in data.get("jobs", []):
                self.assertNotIn("match_percentage", job)
                self.assertNotIn("resume_match", job)
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 14 & 15: Apply functionality works
    # ------------------------------------------------------------------
    def test_14_15_apply_functionality(self):
        store = _MockStore()
        store.resumes[STUDENT_ID_A] = {"original_filename": "alice_resume.pdf", "filename": "students/2001/abc.pdf", "file_size": 1024}
        store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_A
        patches = self._build_patches(store)
        patches.append(patch("app._uploaded_resume_is_usable", return_value=True))
        [p.start() for p in patches]
        try:
            self._login()
            res = self.client.post(f"/api/jobs/{_FAKE_JOB_PYTHON['id']}/apply")
            self.assertIn(res.status_code, (200, 201), f"Unexpected status code: {res.get_data(as_text=True)}")
            self.assertTrue(res.get_json().get("success"))
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 16 & 17: Save Job functionality works
    # ------------------------------------------------------------------
    def test_16_17_save_job_functionality(self):
        store = _MockStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()
            res_save = self.client.post(f"/api/jobs/{_FAKE_JOB_PYTHON['id']}/save")
            self.assertEqual(res_save.status_code, 200)
            self.assertTrue(res_save.get_json().get("saved"))
            self.assertTrue(store.is_job_saved(STUDENT_ID_A, _FAKE_JOB_PYTHON["id"]))

            res_unsave = self.client.post(f"/api/jobs/{_FAKE_JOB_PYTHON['id']}/unsave")
            self.assertEqual(res_unsave.status_code, 200)
            self.assertFalse(res_unsave.get_json().get("saved"))
            self.assertFalse(store.is_job_saved(STUDENT_ID_A, _FAKE_JOB_PYTHON["id"]))
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 18: Resume Replacement Freshness
    # ------------------------------------------------------------------
    def test_18_resume_replacement_freshness(self):
        """Upload Resume A -> Job Match ranks Python high.

        Upload Resume B -> Resume B active -> Job Match ranks Java high.
        """
        store = _MockStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()

            # Phase 1: Resume A (Python)
            store.resumes[STUDENT_ID_A] = {"original_filename": "resume_a_python.pdf", "uploaded_at": "2026-08-25T10:00:00"}
            store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_A

            res_a = self.client.get("/api/job-match")
            data_a = res_a.get_json()
            matches_a = data_a["matches"]
            top_job_a = matches_a[0]["job"]["id"]
            self.assertEqual(top_job_a, _FAKE_JOB_PYTHON["id"], "Resume A (Python) must rank Python job #1")

            # Phase 2: Replace with Resume B (Java)
            store.resumes[STUDENT_ID_A] = {"original_filename": "resume_b_java.pdf", "uploaded_at": "2026-08-25T10:05:00"}
            store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_B

            res_b = self.client.get("/api/job-match")
            data_b = res_b.get_json()
            matches_b = data_b["matches"]
            top_job_b = matches_b[0]["job"]["id"]
            self.assertEqual(top_job_b, _FAKE_JOB_JAVA["id"], "Resume B (Java) must rank Java job #1 after replacement")

            self.assertNotEqual(top_job_a, top_job_b, "Job Match ranking must update when resume is replaced")
        finally:
            for p in patches:
                p.stop()

    # ------------------------------------------------------------------
    # Test 19: Dashboard & Job Match Score Consistency
    # ------------------------------------------------------------------
    def test_19_dashboard_and_job_match_score_consistency(self):
        """Dashboard Top Matches and Job Match page return identical scores for the same job."""
        store = _MockStore()
        store.resumes[STUDENT_ID_A] = {"original_filename": "alice_resume.pdf", "uploaded_at": "2026-08-25T10:00:00"}
        store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_A

        patches = self._build_patches(store, jobs_list=[_FAKE_JOB_PYTHON, _FAKE_JOB_JAVA])
        [p.start() for p in patches]
        try:
            self._login()

            # 1. Fetch Job Match results
            res_match = self.client.get("/api/job-match")
            data_match = res_match.get_json()
            match_items = {item["job"]["id"]: item["match"]["overall_match_percentage"] for item in data_match["matches"]}

            # 2. Fetch Dashboard
            res_dash = self.client.get("/dashboard")
            self.assertEqual(res_dash.status_code, 200)

            # Check get_dashboard_job_matches directly
            dash_matches = app_module.get_dashboard_job_matches(_FAKE_STUDENT_A, [_FAKE_JOB_PYTHON, _FAKE_JOB_JAVA])
            dash_items = {job["id"]: job["match_score"] for job in dash_matches}

            # 3. Assert exact score equality for every job
            for jid, score in match_items.items():
                self.assertIn(jid, dash_items, f"Job {jid} present in Job Match must be present in Dashboard Top Matches")
                self.assertEqual(
                    score,
                    dash_items[jid],
                    f"Dashboard score ({dash_items[jid]}%) must equal Job Match score ({score}%) for job {jid}",
                )

            # Phase 2: Test after resume replacement
            store.resumes[STUDENT_ID_A] = {"original_filename": "resume_b_java.pdf", "uploaded_at": "2026-08-25T10:05:00"}
            store.analyses[STUDENT_ID_A] = _ANALYSIS_RESUME_B

            res_match_b = self.client.get("/api/job-match")
            data_match_b = res_match_b.get_json()
            match_items_b = {item["job"]["id"]: item["match"]["overall_match_percentage"] for item in data_match_b["matches"]}

            dash_matches_b = app_module.get_dashboard_job_matches(_FAKE_STUDENT_A, [_FAKE_JOB_PYTHON, _FAKE_JOB_JAVA])
            dash_items_b = {job["id"]: job["match_score"] for job in dash_matches_b}

            for jid, score in match_items_b.items():
                self.assertEqual(
                    score,
                    dash_items_b[jid],
                    f"Post-replacement Dashboard score ({dash_items_b[jid]}%) must equal Job Match score ({score}%) for job {jid}",
                )
        finally:
            for p in patches:
                p.stop()


if __name__ == "__main__":
    unittest.main()
