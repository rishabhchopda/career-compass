"""
Phase 2A & 2B Tests: Connection Pooling, Transaction Safety, SQLite Isolation, ML Model Singleton Thread-Safety.
"""

from __future__ import annotations

import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module
import database as db
import resume_intelligence


class TestPhase2PoolAndWarmup(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="phase2-pool-test")
        self.client = app_module.app.test_client()

    def test_sqlite_pytest_isolation_intact(self):
        """Verify standard pytest runs use sqlite backend and do NOT touch PostgreSQL pool."""
        self.assertEqual(db.DATABASE_BACKEND, "sqlite")
        self.assertIsNone(db.get_pg_pool())

    def test_pooled_postgres_connection_returns_to_pool_on_close(self):
        """Verify PooledPostgresConnection putconn is called on close()."""
        mock_raw_conn = MagicMock()
        mock_pool = MagicMock()

        pooled_conn = db.PooledPostgresConnection(mock_raw_conn, mock_pool)
        pooled_conn.close()

        mock_pool.putconn.assert_called_once_with(mock_raw_conn)
        self.assertTrue(pooled_conn._closed)

        # Subsequent close calls should be idempotent
        pooled_conn.close()
        self.assertEqual(mock_pool.putconn.call_count, 1)

    def test_pooled_postgres_connection_returns_to_pool_after_exception(self):
        """Verify context manager returns connection to pool even when an exception is raised."""
        mock_raw_conn = MagicMock()
        mock_pool = MagicMock()

        with self.assertRaises(ZeroDivisionError):
            with db.PooledPostgresConnection(mock_raw_conn, mock_pool) as conn:
                _ = 1 / 0

        mock_raw_conn.rollback.assert_called_once()
        mock_pool.putconn.assert_called_once_with(mock_raw_conn)

    def test_get_db_connection_uses_pool_when_postgres_active(self):
        """Verify get_db_connection returns PooledPostgresConnection when DATABASE_BACKEND=postgres."""
        mock_pool = MagicMock()
        mock_conn = MagicMock()
        mock_pool.getconn.return_value = mock_conn

        with patch.object(db, "DATABASE_BACKEND", "postgres"), \
             patch.object(db, "get_pg_pool", return_value=mock_pool):
            
            conn = db.get_db_connection()
            self.assertIsInstance(conn, db.PooledPostgresConnection)
            mock_pool.getconn.assert_called_once()

            conn.close()
            mock_pool.putconn.assert_called_once_with(mock_conn)

    def test_existing_database_helpers_work_with_pooled_connection(self):
        """Verify existing db helper functions execute queries correctly against pooled connections."""
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = {"id": 1, "first_name": "Test", "last_name": "User"}
        
        mock_raw_conn = MagicMock()
        mock_raw_conn.cursor.return_value = mock_cursor
        mock_pool = MagicMock()
        mock_pool.getconn.return_value = mock_raw_conn

        with patch.object(db, "DATABASE_BACKEND", "postgres"), \
             patch.object(db, "get_pg_pool", return_value=mock_pool):
            
            student = db.get_student_by_id(1)
            self.assertIsNotNone(student)
            self.assertEqual(student["first_name"], "Test")
            mock_pool.putconn.assert_called_once_with(mock_raw_conn)

    def test_ml_model_initialized_only_once_under_concurrent_access(self):
        """Verify concurrent requests initialize SentenceTransformer exactly once."""
        mock_model_instance = MagicMock()
        init_counter = {"count": 0}

        def _slow_init(name, **kwargs):
            init_counter["count"] += 1
            return mock_model_instance

        with patch.object(resume_intelligence, "_MODEL_INSTANCE", None), \
             patch.object(resume_intelligence, "_MODEL_LOAD_ATTEMPTED", False), \
             patch.object(resume_intelligence, "_MODEL_FAILED", False), \
             patch("sentence_transformers.SentenceTransformer", side_effect=_slow_init):

            def _worker():
                return resume_intelligence._get_sentence_transformer()

            with ThreadPoolExecutor(max_workers=10) as executor:
                futures = [executor.submit(_worker) for _ in range(10)]
                results = [f.result() for f in futures]

            self.assertEqual(init_counter["count"], 1, "SentenceTransformer must be initialized exactly once")
            for res in results:
                self.assertIs(res, mock_model_instance)

    def test_tfidf_fallback_remains_functional_when_model_fails(self):
        """Verify semantic similarity gracefully falls back to TF-IDF when SentenceTransformer is unavailable."""
        with patch.object(resume_intelligence, "_MODEL_INSTANCE", None), \
             patch.object(resume_intelligence, "_MODEL_LOAD_ATTEMPTED", True), \
             patch.object(resume_intelligence, "_MODEL_FAILED", True):

            score = resume_intelligence.compute_semantic_similarity("Python developer", "Python software engineer")
            self.assertIsInstance(score, float)
            self.assertGreater(score, 0.0)
            self.assertLessEqual(score, 1.0)


if __name__ == "__main__":
    unittest.main()
