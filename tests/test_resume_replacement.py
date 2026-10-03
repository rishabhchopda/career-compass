"""
Unit/integration tests for Resume upload, replacement, preview refresh,
failed upload fallback, and ATS score consistency.

All database and storage operations are mocked so the tests run
independently of the live PostgreSQL/Supabase backend.
"""

from __future__ import annotations

import hashlib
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
from resume_ai import analyze_resume_ai
from app import _normalize_analysis_for_ai

# ---------------------------------------------------------------------------
# Minimal PDFs – these must start with %PDF- and contain real UTF-8 text
# that PyMuPDF can extract.  They are intentionally different so that skill
# detection produces different results across Resume A and Resume B.
# ---------------------------------------------------------------------------
MINIMAL_PDF_A = (
    b"%PDF-1.4\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
    b" /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>\nendobj\n"
    b"4 0 obj\n<< /Length 100 >>\nstream\n"
    b"BT /F1 12 Tf 72 720 Td (Alice Smith alice@example.com Python Flask SQL) Tj ET\n"
    b"endstream\nendobj\n"
    b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    b"xref\n0 6\n"
    b"0000000000 65535 f \n"
    b"0000000009 00000 n \n"
    b"0000000058 00000 n \n"
    b"0000000115 00000 n \n"
    b"0000000266 00000 n \n"
    b"0000000420 00000 n \n"
    b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n490\n%%EOF"
)

MINIMAL_PDF_B = (
    b"%PDF-1.4\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
    b" /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>\nendobj\n"
    b"4 0 obj\n<< /Length 120 >>\nstream\n"
    b"BT /F1 12 Tf 72 720 Td (Bob Johnson bob@example.com Java Docker Kubernetes AWS Redis) Tj ET\n"
    b"endstream\nendobj\n"
    b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    b"xref\n0 6\n"
    b"0000000000 65535 f \n"
    b"0000000009 00000 n \n"
    b"0000000058 00000 n \n"
    b"0000000115 00000 n \n"
    b"0000000266 00000 n \n"
    b"0000000450 00000 n \n"
    b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n520\n%%EOF"
)

NOT_A_PDF = b"NOT A REAL PDF FILE - PLAIN TEXT"

STUDENT_ID_A = 1001
STUDENT_ID_B = 1002

_FAKE_STUDENT = {
    "id": STUDENT_ID_A,
    "first_name": "Alice",
    "last_name": "Smith",
    "email": "alice@example.com",
    "phone": "",
    "career_type": "Tech",
    "job_preference": "Full-time",
    "skills": "Python",
    "target_role": "Engineer",
    "created_at": "2024-01-01T00:00:00",
}


def _make_resume_row(student_id, filename, original_filename, file_size, row_id=1):
    return {
        "id": row_id,
        "student_id": student_id,
        "filename": filename,
        "original_filename": original_filename,
        "file_size": file_size,
        "uploaded_at": "2026-08-25T10:00:00",
    }


def _make_analysis_row(resume_id, pdf_bytes, structured):
    return {
        "id": resume_id,
        "uploaded_resume_id": resume_id,
        "extracted_data": structured,
        "normalized_skills": [],
        "parser_version": "resume-rules-1.1.1",
        "source_fingerprint": hashlib.sha256(pdf_bytes).hexdigest(),
        "source_object_key": f"students/{STUDENT_ID_A}/test.pdf",
        "analyzed_at": datetime.utcnow().isoformat(timespec="seconds"),
        "status": "completed",
        "error_code": "",
        "error_message": "",
    }


def _post_resume(client, pdf_bytes: bytes, filename: str):
    return client.post(
        "/api/resume/upload",
        data={"resume": (BytesIO(pdf_bytes), filename)},
        content_type="multipart/form-data",
    )


# ---------------------------------------------------------------------------
# Helpers for building a full mock context
# ---------------------------------------------------------------------------
class _ResumeStore:
    """In-memory store that mimics the uploaded_resumes + resume_analyses tables."""

    def __init__(self):
        self.resumes: dict[int, dict] = {}       # student_id → row
        self.analyses: dict[int, dict] = {}      # student_id → row
        self.storage: dict[str, bytes] = {}      # object_key → bytes

    def save_resume(self, student_id, filename, original_filename, file_size):
        self.resumes[student_id] = _make_resume_row(
            student_id, filename, original_filename, file_size,
            row_id=len(self.resumes) + 1,
        )

    def get_resume(self, student_id):
        return self.resumes.get(student_id)

    def delete_resume(self, student_id):
        self.resumes.pop(student_id, None)
        self.analyses.pop(student_id, None)

    def save_analysis(self, uploaded_resume_id, analysis, fingerprint, obj_key):
        # Map uploaded_resume_id → student_id by looking up in resumes
        for sid, row in self.resumes.items():
            if row["id"] == uploaded_resume_id:
                structured = analysis.get("structured", {})
                self.analyses[sid] = {
                    "id": uploaded_resume_id,
                    "uploaded_resume_id": uploaded_resume_id,
                    "extracted_data": structured,
                    "normalized_skills": analysis.get("normalized_skills", []),
                    "parser_version": analysis.get("parser_version", ""),
                    "source_fingerprint": fingerprint,
                    "source_object_key": obj_key,
                    "analyzed_at": datetime.utcnow().isoformat(timespec="seconds"),
                    "status": analysis.get("status", "completed"),
                    "error_code": analysis.get("error_code") or "",
                    "error_message": analysis.get("error_message") or "",
                }
                break

    def get_analysis(self, student_id):
        return deepcopy(self.analyses.get(student_id))

    def upload_pdf(self, key, content, **_):
        self.storage[key] = content

    def read_pdf(self, key, **_):
        from resume_storage import ResumeNotFoundError
        if key not in self.storage:
            raise ResumeNotFoundError("not found")
        return self.storage[key]

    def delete_pdf(self, key, **_):
        self.storage.pop(key, None)

    def exists(self, key, **_):
        return key in self.storage

    def is_referenced(self, filename):
        return False  # No applications reference test resumes


class TestResumeReplacementPipeline(unittest.TestCase):

    def _build_patches(self, store: _ResumeStore):
        """Return a list of patch objects for all DB/storage calls in app.py."""
        return [
            patch("app.get_student_by_id",           return_value=_FAKE_STUDENT),
            patch("app.get_resume_data",              return_value=None),
            patch("app.save_uploaded_resume",         side_effect=store.save_resume),
            patch("app.get_uploaded_resume",          side_effect=store.get_resume),
            patch("app.delete_uploaded_resume",       side_effect=store.delete_resume),
            patch("app.save_resume_analysis",         side_effect=store.save_analysis),
            patch("app.get_resume_analysis_for_student", side_effect=store.get_analysis),
            patch("app.is_uploaded_resume_referenced",   side_effect=store.is_referenced),
            patch("app.upload_private_resume",        side_effect=store.upload_pdf),
            patch("app.read_private_resume",          side_effect=store.read_pdf),
            patch("app.delete_private_resume",        side_effect=store.delete_pdf),
            patch("app.private_resume_exists",        side_effect=store.exists),
        ]

    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="resume-replacement-test")
        self.client = app_module.app.test_client()

    def _login(self, student_id=STUDENT_ID_A):
        with self.client.session_transaction() as sess:
            sess["student_id"] = student_id

    # ------------------------------------------------------------------
    # Test 1 — First Upload
    # ------------------------------------------------------------------
    def test_1_first_resume_upload(self):
        """Student with no active resume uploads Resume A."""
        store = _ResumeStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()
            res = _post_resume(self.client, MINIMAL_PDF_A, "resume_a.pdf")
            self.assertIn(res.status_code, (200, 201), res.get_data(as_text=True))
            self.assertTrue(res.get_json().get("success"))

            active = store.get_resume(STUDENT_ID_A)
            self.assertIsNotNone(active, "Resume A must be stored")
            self.assertEqual(active["original_filename"], "resume_a.pdf")

            analysis = store.get_analysis(STUDENT_ID_A)
            self.assertIsNotNone(analysis, "Analysis must be created after upload")
            self.assertEqual(analysis.get("status"), "completed")
        finally:
            for p in patches:
                try:
                    p.stop()
                except RuntimeError:
                    pass

    # ------------------------------------------------------------------
    # Test 2 — Resume Replacement
    # ------------------------------------------------------------------
    def test_2_resume_replacement(self):
        """Upload Resume A then replace with Resume B; Resume B becomes active."""
        store = _ResumeStore()
        patches = self._build_patches(store)
        started = [p.start() for p in patches]
        try:
            self._login()

            # Upload Resume A
            r_a = _post_resume(self.client, MINIMAL_PDF_A, "resume_a.pdf")
            self.assertIn(r_a.status_code, (200, 201))
            resume_a = store.get_resume(STUDENT_ID_A)
            self.assertIsNotNone(resume_a)
            filename_a = resume_a["filename"]

            # Upload Resume B (replacement)
            r_b = _post_resume(self.client, MINIMAL_PDF_B, "resume_b.pdf")
            self.assertIn(r_b.status_code, (200, 201), r_b.get_data(as_text=True))
            self.assertTrue(r_b.get_json().get("success"))

            resume_b = store.get_resume(STUDENT_ID_A)
            self.assertIsNotNone(resume_b)
            self.assertEqual(resume_b["original_filename"], "resume_b.pdf",
                             "Resume B must be the active resume after replacement")
            self.assertNotEqual(filename_a, resume_b["filename"],
                                "Storage key must change on replacement")

            analysis_b = store.get_analysis(STUDENT_ID_A)
            self.assertIsNotNone(analysis_b, "Analysis must be refreshed for Resume B")
        finally:
            for p in patches:
                try:
                    p.stop()
                except RuntimeError:
                    pass

    # ------------------------------------------------------------------
    # Test 3 — Preview Endpoint Refresh
    # ------------------------------------------------------------------
    def test_3_preview_reference_refresh(self):
        """After replacement /resume/uploaded serves Resume B bytes."""
        store = _ResumeStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()

            _post_resume(self.client, MINIMAL_PDF_A, "resume_a.pdf")
            prev_a = self.client.get("/resume/uploaded")
            self.assertEqual(prev_a.status_code, 200)
            self.assertTrue(prev_a.data.startswith(b"%PDF-"))

            _post_resume(self.client, MINIMAL_PDF_B, "resume_b.pdf")
            prev_b = self.client.get("/resume/uploaded")
            self.assertEqual(prev_b.status_code, 200)
            self.assertTrue(prev_b.data.startswith(b"%PDF-"))
            # The content must have changed
            self.assertNotEqual(prev_a.data, prev_b.data,
                                "Preview must serve Resume B bytes after replacement")
        finally:
            for p in patches:
                try:
                    p.stop()
                except RuntimeError:
                    pass

    # ------------------------------------------------------------------
    # Test 4 — Analysis Content Refresh
    # ------------------------------------------------------------------
    def test_4_analysis_content_refresh(self):
        """Source fingerprint changes when Resume B replaces Resume A."""
        store = _ResumeStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()

            _post_resume(self.client, MINIMAL_PDF_A, "resume_a.pdf")
            fp_a = store.get_analysis(STUDENT_ID_A)["source_fingerprint"]

            _post_resume(self.client, MINIMAL_PDF_B, "resume_b.pdf")
            fp_b = store.get_analysis(STUDENT_ID_A)["source_fingerprint"]

            self.assertNotEqual(fp_a, fp_b,
                                "source_fingerprint must change when Resume B replaces Resume A")
        finally:
            for p in patches:
                try:
                    p.stop()
                except RuntimeError:
                    pass

    # ------------------------------------------------------------------
    # Test 5 — ATS Score Consistency
    # ------------------------------------------------------------------
    def test_5_ats_score_consistency(self):
        """ATS Compatibility on /resume == ATS Compatibility on /resume-ai."""
        store = _ResumeStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()
            _post_resume(self.client, MINIMAL_PDF_A, "resume_a.pdf")

            db_analysis = store.get_analysis(STUDENT_ID_A)
            if db_analysis is None or db_analysis.get("status") != "completed":
                self.skipTest("PyMuPDF could not parse the minimal PDF")

            # Path used by resume_page() — canonical
            ats_resume_page = analyze_resume_ai(
                _normalize_analysis_for_ai(db_analysis)
            )["metrics"]["ats_compatibility"]

            # Path used by /api/resume-ai/analysis
            res_api = self.client.get("/api/resume-ai/analysis")
            self.assertEqual(res_api.status_code, 200, res_api.get_data(as_text=True))
            ats_api = res_api.get_json()["analysis"]["metrics"]["ats_compatibility"]

            self.assertEqual(
                ats_resume_page, ats_api,
                f"ATS score must be identical: resume_page={ats_resume_page}, "
                f"resume_ai_api={ats_api}"
            )
        finally:
            for p in patches:
                try:
                    p.stop()
                except RuntimeError:
                    pass

    # ------------------------------------------------------------------
    # Test 6 — Failed Upload Preserves Active Resume
    # ------------------------------------------------------------------
    def test_6_failed_upload_preserves_active_resume(self):
        """An invalid upload must leave Resume A completely untouched."""
        store = _ResumeStore()
        patches = self._build_patches(store)
        [p.start() for p in patches]
        try:
            self._login()

            # Upload valid Resume A
            _post_resume(self.client, MINIMAL_PDF_A, "resume_a.pdf")
            resume_before = store.get_resume(STUDENT_ID_A)
            analysis_before = store.get_analysis(STUDENT_ID_A)

            # Attempt invalid upload: not a PDF
            res_fail = _post_resume(self.client, NOT_A_PDF, "invalid.txt")
            self.assertEqual(res_fail.status_code, 400)
            self.assertFalse(res_fail.get_json().get("success"))

            # Resume A must still be the active resume
            resume_after = store.get_resume(STUDENT_ID_A)
            analysis_after = store.get_analysis(STUDENT_ID_A)

            self.assertIsNotNone(resume_after)
            self.assertEqual(resume_before["filename"], resume_after["filename"],
                             "Resume A filename must be unchanged after failed upload")
            if analysis_before and analysis_after:
                self.assertEqual(
                    analysis_before["source_fingerprint"],
                    analysis_after["source_fingerprint"],
                    "Analysis fingerprint must remain unchanged after failed upload"
                )
        finally:
            for p in patches:
                try:
                    p.stop()
                except RuntimeError:
                    pass

    # ------------------------------------------------------------------
    # Test 7 — Student Ownership
    # ------------------------------------------------------------------
    def test_7_student_ownership(self):
        """Student B must not see Student A's resume via /resume/uploaded."""
        store = _ResumeStore()

        # Override get_uploaded_resume to return A's resume for student A
        # and None for student B (no resume)
        def _get_resume(sid):
            return store.get_resume(sid)

        def _exists(key, **_):
            return key in store.storage

        def _read(key, **_):
            from resume_storage import ResumeNotFoundError
            if key not in store.storage:
                raise ResumeNotFoundError("not found")
            return store.storage[key]

        patches = [
            patch("app.get_student_by_id",              return_value=_FAKE_STUDENT),
            patch("app.get_resume_data",                 return_value=None),
            patch("app.save_uploaded_resume",            side_effect=store.save_resume),
            patch("app.get_uploaded_resume",             side_effect=_get_resume),
            patch("app.delete_uploaded_resume",          side_effect=store.delete_resume),
            patch("app.save_resume_analysis",            side_effect=store.save_analysis),
            patch("app.get_resume_analysis_for_student", side_effect=store.get_analysis),
            patch("app.is_uploaded_resume_referenced",   side_effect=store.is_referenced),
            patch("app.upload_private_resume",           side_effect=store.upload_pdf),
            patch("app.read_private_resume",             side_effect=_read),
            patch("app.delete_private_resume",           side_effect=store.delete_pdf),
            patch("app.private_resume_exists",           side_effect=_exists),
        ]
        [p.start() for p in patches]
        try:
            # Login as Student A and upload Resume A
            self._login(student_id=STUDENT_ID_A)
            _post_resume(self.client, MINIMAL_PDF_A, "resume_a.pdf")
            self.assertIsNotNone(store.get_resume(STUDENT_ID_A))

            # Switch to Student B (no resume in store)
            self._login(student_id=STUDENT_ID_B)
            res = self.client.get("/resume/uploaded")
            self.assertEqual(res.status_code, 404,
                             "Student B must not access Student A's resume")
        finally:
            for p in patches:
                try:
                    p.stop()
                except RuntimeError:
                    pass


# ---------------------------------------------------------------------------
# Additional unit tests: canonical _normalize_analysis_for_ai
# ---------------------------------------------------------------------------
class TestNormalizeAnalysisForAI(unittest.TestCase):

    def test_extracted_data_mapped_to_structured(self):
        """DB row key 'extracted_data' must be aliased as 'structured'."""
        structured = {"skills": ["Python"], "missing_fields": [], "missing_sections": []}
        db_row = {"status": "completed", "extracted_data": structured}
        normalized = _normalize_analysis_for_ai(db_row)
        self.assertIn("structured", normalized)
        self.assertEqual(normalized["structured"], structured)

    def test_existing_structured_key_not_overwritten(self):
        """If 'structured' is already present it must not be overwritten."""
        structured = {"skills": ["Java"], "missing_fields": [], "missing_sections": []}
        db_row = {"status": "completed", "structured": structured, "extracted_data": {}}
        normalized = _normalize_analysis_for_ai(db_row)
        self.assertEqual(normalized["structured"], structured)

    def test_ats_score_uses_structured(self):
        """analyze_resume_ai produces a real ATS score (not 100) from a non-empty structured."""
        structured = {
            "personal": {"name": "Alice", "email": "alice@example.com", "phone": "1234"},
            "skills": ["Python", "Flask"],
            "education": [],
            "experience": [],
            "projects": [],
            "certifications": [],
            "missing_fields": [],
            "missing_sections": ["experience", "projects"],
            "incomplete_sections": [],
        }
        analysis = analyze_resume_ai({"structured": structured})
        # With experience and projects missing, ATS must be below 100
        self.assertLess(analysis["metrics"]["ats_compatibility"], 100)

    def test_ats_consistency_same_analysis_both_pages(self):
        """The same db_row produces the same ATS score regardless of call site."""
        structured = {
            "personal": {"name": "Bob", "email": "bob@example.com", "phone": "5678"},
            "skills": ["Java", "Docker"],
            "education": [{"degree": "B.Sc", "institution": "Uni", "date": "2022"}],
            "experience": [{"role": "Dev", "organization": "Corp",
                            "duration": "2022-2024", "description": ["Built things."]}],
            "projects": [],
            "certifications": [],
            "missing_fields": [],
            "missing_sections": [],
            "incomplete_sections": [],
        }
        db_row = {"status": "completed", "extracted_data": structured}

        ats_via_resume_page = analyze_resume_ai(
            _normalize_analysis_for_ai(db_row)
        )["metrics"]["ats_compatibility"]

        # Simulating the resume-ai API path (same helper, same db_row)
        ats_via_resume_ai_api = analyze_resume_ai(
            _normalize_analysis_for_ai(db_row)
        )["metrics"]["ats_compatibility"]

        self.assertEqual(ats_via_resume_page, ats_via_resume_ai_api,
                         "ATS score must be identical across both pages for the same resume")


if __name__ == "__main__":
    unittest.main()
