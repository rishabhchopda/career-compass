"""
Unit tests for CareerCompass local OCR fallback resume parsing.
Tests PyMuPDF + pytesseract integration, graceful degradation, and scoring pipeline.
All OCR execution and binary detection are mocked to be environment-independent.
"""

import sys
import unittest
from unittest.mock import MagicMock, patch
import fitz

import resume_ocr
import resume_analysis
from resume_analysis import analyze_pdf_bytes, calculate_resume_skill_score
from resume_ai import analyze_resume_ai
from app import _normalize_analysis_for_ai


def _make_dummy_pdf(text: str = "") -> bytes:
    """Utility helper to generate a minimal valid PDF with optional text."""
    doc = fitz.open()
    page = doc.new_page()
    if text:
        page.insert_text((50, 50), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


class ResumeOcrUnitTests(unittest.TestCase):
    """Tests for resume_ocr module."""

    def test_is_ocr_available_when_pytesseract_missing(self):
        with patch.object(resume_ocr, "PYTESSERACT_AVAILABLE", False):
            self.assertFalse(resume_ocr.is_ocr_available())

    @patch("resume_ocr._resolve_tesseract_binary", return_value=False)
    def test_is_ocr_available_when_binary_missing(self, mock_resolve):
        with patch.object(resume_ocr, "PYTESSERACT_AVAILABLE", True):
            self.assertFalse(resume_ocr.is_ocr_available())

    @patch("resume_ocr._resolve_tesseract_binary", return_value=True)
    def test_is_ocr_available_when_binary_present(self, mock_resolve):
        with patch.object(resume_ocr, "PYTESSERACT_AVAILABLE", True):
            self.assertTrue(resume_ocr.is_ocr_available())

    @patch("resume_ocr.is_ocr_available", return_value=False)
    def test_extract_text_with_ocr_graceful_when_unavailable(self, mock_avail):
        pdf_bytes = _make_dummy_pdf("")
        text, meta = resume_ocr.extract_text_with_ocr(pdf_bytes)
        self.assertEqual(text, "")
        self.assertFalse(meta["ocr_available"])
        self.assertFalse(meta["success"])
        self.assertIn("not installed", meta["error"])

    @patch("resume_ocr.is_ocr_available", return_value=True)
    @patch("resume_ocr.pytesseract")
    def test_extract_text_with_ocr_success(self, mock_tesseract, mock_avail):
        mock_tesseract.image_to_string.return_value = "Python Developer with SQL, Docker, and React experience."
        pdf_bytes = _make_dummy_pdf("")  # empty PDF text

        text, meta = resume_ocr.extract_text_with_ocr(pdf_bytes, max_pages=3)
        self.assertTrue(meta["ocr_available"])
        self.assertTrue(meta["success"])
        self.assertEqual(meta["method"], "ocr")
        self.assertGreater(meta["characters_extracted"], 0)
        self.assertIn("Python Developer", text)

    @patch("resume_ocr.is_ocr_available", return_value=True)
    @patch("resume_ocr.pytesseract")
    def test_extract_text_with_ocr_exception_handled(self, mock_tesseract, mock_avail):
        mock_tesseract.image_to_string.side_effect = RuntimeError("Tesseract crash")
        pdf_bytes = _make_dummy_pdf("")

        text, meta = resume_ocr.extract_text_with_ocr(pdf_bytes)
        self.assertEqual(text, "")
        self.assertFalse(meta["success"])
        self.assertIn("Tesseract crash", meta["error"])


class ResumeOcrIntegrationPipelineTests(unittest.TestCase):
    """Tests for analyze_pdf_bytes with OCR fallback integration."""

    def test_normal_text_extraction_takes_priority_and_skips_ocr(self):
        pdf_bytes = _make_dummy_pdf(
            "Jane Doe\nEmail: jane@example.com\nSkills: Python, Java, PostgreSQL, Docker\nExperience: Senior Software Engineer at Tech Corp."
        )

        with patch("resume_analysis.extract_text_with_ocr") as mock_ocr:
            res = analyze_pdf_bytes(pdf_bytes)
            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["extraction_method"], "text")
            self.assertIsNone(res["ocr_metadata"])
            mock_ocr.assert_not_called()

    @patch("resume_analysis.extract_text_with_ocr")
    def test_ocr_fallback_triggered_when_normal_text_empty(self, mock_ocr):
        pdf_bytes = _make_dummy_pdf("")  # 0 text
        mock_ocr.return_value = (
            "Alex Smith\nEmail: alex@smith.org\nSkills: Python, Flask, Redis, PostgreSQL\nExperience: Backend Developer",
            {
                "method": "ocr",
                "pages_processed": 1,
                "characters_extracted": 100,
                "ocr_available": True,
                "success": True,
                "error": None,
            },
        )

        res = analyze_pdf_bytes(pdf_bytes)
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["extraction_method"], "ocr")
        self.assertIsNotNone(res["ocr_metadata"])
        self.assertEqual(res["structured"]["personal"]["email"], "alex@smith.org")
        self.assertIn("Python", res["structured"]["skills"])
        self.assertIn("Flask", res["structured"]["skills"])

    @patch("resume_analysis.extract_text_with_ocr")
    def test_ocr_generated_analysis_receives_normal_score(self, mock_ocr):
        pdf_bytes = _make_dummy_pdf("")
        ocr_text = (
            "Senior Developer\nEmail: dev@company.com\nPhone: 555-0199\n"
            "Skills: Python, Java, JavaScript, React, Docker, Kubernetes, AWS, PostgreSQL, Redis, Git\n"
            "Projects: Built scalable microservices architecture."
        )
        mock_ocr.return_value = (
            ocr_text,
            {"method": "ocr", "pages_processed": 1, "characters_extracted": len(ocr_text), "ocr_available": True, "success": True, "error": None},
        )

        res = analyze_pdf_bytes(pdf_bytes)
        self.assertEqual(res["status"], "completed")

        score_res = calculate_resume_skill_score(res)
        self.assertTrue(score_res["available"])
        self.assertGreaterEqual(score_res["score"], 50)
        self.assertGreaterEqual(score_res["skill_count"], 5)

    @patch("resume_analysis.extract_text_with_ocr")
    def test_ocr_generated_analysis_works_with_resume_ai(self, mock_ocr):
        pdf_bytes = _make_dummy_pdf("")
        ocr_text = "Full Stack Engineer\nEmail: dev@test.com\nSkills: Python, React, PostgreSQL, Docker"
        mock_ocr.return_value = (
            ocr_text,
            {"method": "ocr", "pages_processed": 1, "characters_extracted": len(ocr_text), "ocr_available": True, "success": True, "error": None},
        )

        res = analyze_pdf_bytes(pdf_bytes)
        self.assertEqual(res["status"], "completed")

        ai_payload = _normalize_analysis_for_ai(res)
        ai_res = analyze_resume_ai(ai_payload)

        self.assertIn("overall_score", ai_res)
        self.assertIn("metrics", ai_res)
        self.assertIn("suggestions", ai_res)

    @patch("resume_analysis.extract_text_with_ocr")
    def test_both_methods_fail_handled_gracefully(self, mock_ocr):
        pdf_bytes = _make_dummy_pdf("")
        mock_ocr.return_value = (
            "",
            {"method": "ocr", "pages_processed": 1, "characters_extracted": 0, "ocr_available": False, "success": False, "error": "Tesseract not installed"},
        )

        res = analyze_pdf_bytes(pdf_bytes)
        self.assertIn(res["status"], ("empty", "scanned"))
        self.assertEqual(res["error_code"], "no_extractable_text")
        self.assertIn("Tesseract OCR is not available", res["error_message"])


if __name__ == "__main__":
    unittest.main()
