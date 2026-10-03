"""
Tests for Phase 1 Performance Optimizations:
1. Dashboard DB query deduplication and metrics correctness.
2. Candidate resume embedding reuse during job matching.
3. Safe local HuggingFace model loading and fallback.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module
import database as db
import resume_intelligence
import job_matching


class Phase1OptimizationTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="phase1-opt-test")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["student_id"] = 7

    @staticmethod
    def _sample_student():
        return {
            "id": 7,
            "first_name": "Test",
            "last_name": "Student",
            "email": "test@example.com",
            "phone": "9876543210",
            "career_type": "Student",
            "job_preference": "Full-Time Job",
            "skills": "Python, React",
            "target_role": "Software Engineer",
            "location": "Bengaluru",
            "website": "example.com"
        }

    @staticmethod
    def _sample_resume():
        return {"filename": "students/7/resume.pdf", "file_size": 100}

    @staticmethod
    def _sample_analysis():
        return {
            "status": "completed",
            "extracted_data": {
                "skills": ["Python", "React"],
                "experience": [{"role": "Developer", "organization": "Acme", "description": ["Built web apps"]}],
                "projects": [{"name": "Portfolio", "technologies": ["Python"], "description": ["Personal site"]}]
            }
        }

    def test_dashboard_deduplicates_resume_db_queries(self):
        """Dashboard keeps its existing resume lookups but does not rank jobs."""
        student = self._sample_student()
        uploaded = self._sample_resume()
        analysis = self._sample_analysis()
        
        metrics = {
            "application_count": 2,
            "interview_count": 0,
            "application_week_delta": 1,
            "interview_week_delta": 0,
            "chart": {"labels": ["Jan"], "applications": [2], "interviews": [0]},
            "has_activity": True,
            "has_resume": True,
        }

        with patch.object(app_module, "get_student_by_id", return_value=student), \
             patch.object(app_module, "get_uploaded_resume", return_value=uploaded) as mock_uploaded, \
             patch.object(app_module, "get_resume_analysis_for_student", return_value=analysis) as mock_analysis, \
             patch.object(app_module, "get_student_dashboard_metrics", return_value=metrics) as mock_metrics, \
             patch.object(app_module, "get_active_jobs_for_matching", return_value=[]), \
             patch.object(app_module, "get_canonical_job_matches_for_student") as canonical_matches:
            
            response = self.client.get("/dashboard")
            
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_uploaded.call_count, 1, "get_uploaded_resume must be called exactly once")
        self.assertEqual(mock_analysis.call_count, 1, "get_resume_analysis_for_student must be called exactly once")
        mock_metrics.assert_called_once_with(7, has_resume=True)
        canonical_matches.assert_not_called()

    def test_resume_listing_uses_metadata_without_storage_head(self):
        """Recruiter list pages must defer private-object checks until access."""
        applications = [{
            "id": 44, "student_id": 7, "student_name": "Test Student",
            "student_email": "test@example.com", "student_phone": "",
            "job_title": "Engineer", "applied_at": "2026-08-16",
            "status": "Applied", "current_resume_filename": "students/7/current.pdf",
            "current_resume_file_size": 200,
        }]
        with self.client.session_transaction() as session:
            session.clear()
            session["recruiter_id"] = 3

        with patch.object(app_module, "get_applications_for_recruiter", return_value=applications), \
             patch.object(app_module, "get_recruiter_by_id", return_value={"account_status": "Active"}), \
             patch.object(app_module, "private_resume_exists") as exists:
            response = self.client.get("/recruiter/applicants")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"View Resume", response.data)
        exists.assert_not_called()

    def test_dashboard_metrics_correctness_when_has_resume_passed(self):
        """Verify get_student_dashboard_metrics respects pre-fetched has_resume parameter."""
        with patch.object(db, "get_db_connection") as mock_conn:
            cursor = MagicMock()
            mock_conn.return_value.cursor.return_value = cursor
            
            cursor.fetchone.side_effect = [
                {"application_count": 5, "current_week_applications": 2, "previous_week_applications": 1, "interview_count": 1},
                {"current_week_interviews": 1, "previous_week_interviews": 0},
            ]
            cursor.fetchall.side_effect = [
                [{"month": "2026-08", "count": 5}],
                [{"month": "2026-08", "count": 1}],
            ]
            
            res = db.get_student_dashboard_metrics(7, has_resume=True)
            self.assertTrue(res["has_resume"])
            self.assertEqual(res["application_count"], 5)
            self.assertEqual(res["interview_count"], 1)

    def test_candidate_resume_embedding_calculated_once_per_matching_operation(self):
        """Verify candidate resume text is encoded only once across multiple job comparisons."""
        analysis = self._sample_analysis()
        jobs = [
            {"id": 1, "title": "Dev 1", "skills": "Python", "description": "Backend", "created_at": "2026-08-01"},
            {"id": 2, "title": "Dev 2", "skills": "React", "description": "Frontend", "created_at": "2026-08-01"},
            {"id": 3, "title": "Dev 3", "skills": "Python, React", "description": "Fullstack", "created_at": "2026-08-01"},
        ]

        dummy_embedding = "dummy_embedding_tensor"

        with patch.object(app_module, "get_uploaded_resume", return_value=self._sample_resume()), \
             patch.object(app_module, "get_resume_analysis_for_student", return_value=analysis), \
             patch.object(
                 app_module, "get_student_job_interaction_ids", return_value=(set(), set())
             ) as mock_interactions, \
             patch("resume_intelligence.encode_text", return_value=dummy_embedding) as mock_encode, \
             patch("job_matching.calculate_hybrid_job_match", wraps=job_matching.calculate_hybrid_job_match) as mock_hybrid:
            
            has_resume, matches = app_module.get_canonical_job_matches_for_student(7, jobs=jobs)
            
        self.assertTrue(has_resume)
        self.assertEqual(len(matches), 3)
        mock_interactions.assert_called_once_with(7)
        self.assertEqual(mock_encode.call_count, 1, "encode_text for candidate resume must be called only once for all 3 jobs")
        # Verify each job comparison received the pre-encoded resume_embedding
        for call_args in mock_hybrid.call_args_list:
            self.assertEqual(call_args.kwargs.get("resume_embedding"), dummy_embedding)

    def test_local_model_loading_prefers_cache_with_fallback(self):
        """Verify _get_sentence_transformer tries local_files_only=True first."""
        with patch.object(resume_intelligence, "_MODEL_LOAD_ATTEMPTED", False), \
             patch.object(resume_intelligence, "_MODEL_INSTANCE", None), \
             patch.object(resume_intelligence, "_MODEL_FAILED", False):
            
            mock_st = MagicMock()
            with patch("sentence_transformers.SentenceTransformer", return_value=mock_st) as mock_cls:
                model = resume_intelligence._get_sentence_transformer()
                self.assertIsNotNone(model)
                mock_cls.assert_called_once_with("all-MiniLM-L6-v2", local_files_only=True)

    def test_model_failure_handled_safely(self):
        """Verify network or model load failure gracefully falls back to TF-IDF."""
        with patch.object(resume_intelligence, "_MODEL_LOAD_ATTEMPTED", False), \
             patch.object(resume_intelligence, "_MODEL_INSTANCE", None), \
             patch.object(resume_intelligence, "_MODEL_FAILED", False):
            
            with patch("sentence_transformers.SentenceTransformer", side_effect=Exception("Model unavailable")):
                score = resume_intelligence.compute_semantic_similarity("Python developer", "Python engineer")
                self.assertIsInstance(score, float)
                self.assertGreaterEqual(score, 0.0)
                self.assertLessEqual(score, 1.0)


if __name__ == "__main__":
    unittest.main()
