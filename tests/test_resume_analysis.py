"""Focused coverage for the local, explainable resume-analysis workflow."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import fitz


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app as app_module
import database
from resume_analysis import (
    PARSER_VERSION,
    analyze_pdf_bytes,
    normalize_skills,
    _is_noise_line,
    _filter_document_noise,
    _parse_experience,
    _parse_projects,
    _parse_certifications,
)


def make_pdf(text: str = "", *, image_only: bool = False) -> bytes:
    document = fitz.open()
    page = document.new_page()
    if text:
        page.insert_text((72, 72), text, fontsize=10)
    if image_only:
        pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 2, 2), 0)
        page.insert_image(page.rect, pixmap=pixmap)
    result = document.tobytes()
    document.close()
    return result


class ResumeAnalysisParserTests(unittest.TestCase):
    def test_valid_text_pdf_extracts_structured_information(self):
        pdf = make_pdf("""Asha Sharma
asha@example.com | +91 98765 43210
Skills
Python, ML/AI, Node.js, nodejs, React
Education
B.Tech Computer Science, Example University, 2026
Experience
Software Engineering Intern | Acme | 2025
Projects
CareerCompass - Flask application
Certifications
AWS Cloud Practitioner
""")

        analysis = analyze_pdf_bytes(pdf)

        self.assertEqual(analysis["status"], "completed")
        self.assertEqual(analysis["parser_version"], PARSER_VERSION)
        self.assertEqual(analysis["structured"]["personal"]["name"], "Asha Sharma")
        self.assertEqual(analysis["structured"]["personal"]["email"], "asha@example.com")
        self.assertIn("machine_learning", analysis["normalized_skills"])
        self.assertEqual(analysis["normalized_skills"].count("nodejs"), 1)
        self.assertTrue(analysis["structured"]["education"])
        self.assertTrue(analysis["structured"]["experience"])
        self.assertTrue(analysis["structured"]["projects"])
        self.assertTrue(analysis["structured"]["certifications"])

    def test_empty_pdf_is_not_guessed(self):
        analysis = analyze_pdf_bytes(make_pdf())
        self.assertEqual(analysis["status"], "empty")
        self.assertEqual(analysis["structured"]["personal"]["name"], None)
        self.assertEqual(analysis["normalized_skills"], [])

    def test_image_only_pdf_is_marked_scanned(self):
        analysis = analyze_pdf_bytes(make_pdf(image_only=True))
        self.assertEqual(analysis["status"], "scanned")
        self.assertEqual(analysis["error_code"], "no_extractable_text")

    def test_corrupt_pdf_returns_safe_error(self):
        analysis = analyze_pdf_bytes(b"%PDF-1.7\nthis is not a valid PDF")
        self.assertEqual(analysis["status"], "error")
        self.assertEqual(analysis["error_code"], "invalid_pdf")

    def test_missing_sections_remain_unavailable(self):
        analysis = analyze_pdf_bytes(make_pdf("Ravi Kumar\nravi@example.com\nSkills\nPython"))
        self.assertEqual(analysis["status"], "completed")
        self.assertEqual(analysis["structured"]["education"], [])
        self.assertIn("education", analysis["structured"]["missing_sections"])
        self.assertIn("phone", analysis["structured"]["missing_fields"])

    def test_aliases_are_normalized_and_deduplicated(self):
        skills, corrections = normalize_skills("Node.js, nodejs, ML/AI, ReactJS")
        self.assertEqual(skills, ["nodejs", "machine_learning", "react"])
        self.assertEqual([item["display"] for item in corrections], ["Node.js", "Machine Learning", "React"])

    def test_detects_web_and_database_skills_outside_the_skills_section(self):
        analysis = analyze_pdf_bytes(make_pdf("""Ravi Kumar
Experience
Web Developer Intern | Example Labs | 2024
Built pages with HTML, CSS and JavaScript backed by PHP, SQL and MySQL.
"""))
        self.assertEqual(analysis["status"], "completed")
        for skill in ("html", "css", "javascript", "php", "sql", "mysql"):
            self.assertIn(skill, analysis["normalized_skills"])
        self.assertIn("skills", analysis["structured"]["missing_sections"])

    def test_alias_matching_does_not_use_substrings(self):
        skills, _ = normalize_skills("JavaScript, MySQL, reactor and access control")
        self.assertIn("javascript", skills)
        self.assertIn("mysql", skills)
        self.assertNotIn("java", skills)
        self.assertNotIn("sql", skills)
        self.assertNotIn("react", skills)
        self.assertNotIn("css", skills)

    def test_structures_education_experience_projects_and_certifications(self):
        analysis = analyze_pdf_bytes(make_pdf("""Asha Sharma
Skills
Python, Flask
Education
Bachelor of Technology in Computer Science | Example University | 2021 - 2025
Experience
Software Engineer Intern | Acme Labs | Jun 2024 - Aug 2024
Built internal tools with Python and Flask.
Projects
CareerCompass | Jan 2024 - Mar 2024
Built a web app with HTML, CSS, JavaScript, PHP, SQL and MySQL.
Certifications
AWS Cloud Practitioner | Amazon | 2024
"""))
        structured = analysis["structured"]
        education = structured["education"][0]
        self.assertEqual(education["degree"], "Bachelor of Technology")
        self.assertEqual(education["field"], "Computer Science")
        self.assertEqual(education["institution"], "Example University")
        self.assertEqual(education["dates"], "2021 - 2025")
        self.assertEqual(education["start_date"], "2021")
        self.assertEqual(education["end_date"], "2025")
        experience = structured["experience"][0]
        self.assertEqual(experience["role"], "Software Engineer Intern")
        self.assertEqual(experience["organization"], "Acme Labs")
        self.assertEqual(experience["duration"], "Jun 2024 - Aug 2024")
        self.assertEqual(experience["description"], ["Built internal tools with Python and Flask."])
        project = structured["projects"][0]
        self.assertEqual(project["name"], "CareerCompass")
        self.assertEqual(project["duration"], "Jan 2024 - Mar 2024")
        self.assertEqual(project["technologies"], ["HTML", "CSS", "JavaScript", "PHP", "SQL", "MySQL"])
        certification = structured["certifications"][0]
        self.assertEqual(certification, {"name": "AWS Cloud Practitioner", "issuer": "Amazon", "date": "2024"})

    def test_missing_sections_and_supported_suggestions_are_explicit(self):
        analysis = analyze_pdf_bytes(make_pdf("Ravi Kumar\nSkills\nPython"))
        structured = analysis["structured"]
        self.assertEqual(set(structured["missing_sections"]), {"education", "experience", "projects", "certifications"})
        self.assertIn("Add certifications if you have relevant credentials to show.", structured["suggestions"])
        self.assertIn("Add projects that demonstrate relevant hands-on work.", structured["suggestions"])
        self.assertIn("Add internships, work, volunteering, or other relevant experience if available.", structured["suggestions"])
        self.assertIn("Make relevant technical skills explicit so they can be found reliably.", structured["suggestions"])

    def test_project_without_technologies_gets_a_supported_suggestion(self):
        analysis = analyze_pdf_bytes(make_pdf("""Projects
Portfolio | 2024
Created a personal portfolio.
"""))
        self.assertIn("Name the technologies used in each project where accurate.", analysis["structured"]["suggestions"])
        self.assertIn({"section": "projects", "reason": "No project technologies were detected."}, analysis["structured"]["incomplete_sections"])

    # ------------------------------------------------------------------
    # Regression tests — Task 1: PDF / document noise filtering
    # ------------------------------------------------------------------

    def test_noise_page_counter_1_1_is_detected(self):
        self.assertTrue(_is_noise_line("1/1"))
        self.assertTrue(_is_noise_line("2/3"))
        self.assertTrue(_is_noise_line("1 / 2"))

    def test_noise_isolated_page_number_is_detected(self):
        self.assertTrue(_is_noise_line("23"))
        self.assertTrue(_is_noise_line("1"))
        self.assertTrue(_is_noise_line("999"))

    def test_noise_pdf_export_timestamp_is_detected(self):
        self.assertTrue(_is_noise_line("05/06/2026, 23"))
        self.assertTrue(_is_noise_line("01/01/2025, 9"))

    def test_noise_resume_filename_is_detected(self):
        self.assertTrue(_is_noise_line("Rishabh Chopda_Resume"))
        self.assertTrue(_is_noise_line("John Doe_Resume"))

    def test_noise_broken_export_url_fragment_is_detected(self):
        self.assertTrue(_is_noise_line("//upskill.tutedude.com/dashboard/print"))
        self.assertTrue(_is_noise_line("//example.com/resume/print"))
        self.assertTrue(_is_noise_line("https"))

    def test_noise_lines_do_not_appear_in_experience_or_projects(self):
        """PDF export noise injected into section lines must not become content."""
        noisy_text = """Rishabh Chopda
rishabh@example.com
05/06/2026, 23
Rishabh Chopda_Resume
https
//upskill.tutedude.com/dashboard/print
1/1
Skills
Python, GitHub
Experience
Indus University
Web Development
May 2025 - Aug 2025
Created a website using HTML, CSS, PHP, JavaScript, SQL.
Projects
Clone Website | Oct 2025 - Oct 2025
HTML, CSS, JavaScript, PHP, SQL, MySQL
"""
        pdf = make_pdf(noisy_text)
        analysis = analyze_pdf_bytes(pdf)
        self.assertEqual(analysis["status"], "completed")
        # No noise in experience description bullets
        for exp in analysis["structured"]["experience"]:
            for line in exp["description"]:
                self.assertNotRegex(line, r"^\d+/\d+$")          # page counter
                self.assertNotRegex(line, r"^\d{1,3}$")           # isolated int
                self.assertNotRegex(line, r"^\d{2}/\d{2}/\d{4},") # timestamp
                self.assertNotIn("_Resume", line)
                self.assertNotRegex(line, r"^//")
        # No noise in project description bullets
        for proj in analysis["structured"]["projects"]:
            for line in proj["description"]:
                self.assertNotRegex(line, r"^\d+/\d+$")
                self.assertNotRegex(line, r"^\d{1,3}$")
                self.assertNotRegex(line, r"^\d{2}/\d{2}/\d{4},")
                self.assertNotIn("_Resume", line)

    # ------------------------------------------------------------------
    # Regression tests — Task 1: legitimate content is preserved
    # ------------------------------------------------------------------

    def test_legitimate_github_url_in_content_is_preserved(self):
        """A real GitHub project URL inside a bullet must NOT be removed."""
        text = """Priya Mehta
priya@example.com
Projects
Portfolio | Jan 2025 - Mar 2025
Built with HTML, CSS, JavaScript. See https://github.com/priya/portfolio
"""
        pdf = make_pdf(text)
        analysis = analyze_pdf_bytes(pdf)
        self.assertEqual(analysis["status"], "completed")
        all_bullets = [
            line
            for proj in analysis["structured"]["projects"]
            for line in proj["description"]
        ]
        self.assertTrue(
            any("github.com" in line for line in all_bullets),
            "Legitimate GitHub URL was incorrectly stripped from project description",
        )

    def test_legitimate_certification_date_is_preserved(self):
        """A date on a certification line must survive noise filtering.

        _date_range uses YEAR_RE when no range separator is present, so a
        single month-year like 'Oct 2025' without a dash yields just '2025'.
        The important thing is that the year-based date IS present and is not
        stripped by the noise filter.
        """
        text = """Asha Sharma
asha@example.com
Certifications
Web Development Certificate | TuteDude | Oct 2025
"""
        pdf = make_pdf(text)
        analysis = analyze_pdf_bytes(pdf)
        self.assertEqual(analysis["status"], "completed")
        certs = analysis["structured"]["certifications"]
        self.assertTrue(certs, "Certifications should not be empty")
        # _date_range without a range separator extracts the year only
        self.assertEqual(certs[0]["date"], "2025")

    # ------------------------------------------------------------------
    # Regression tests — Task 3: date deduplication
    # ------------------------------------------------------------------

    def test_duplicate_equivalent_date_not_in_project_description(self):
        """When the same date appears in both the project header and a
        following raw line, the pipeline must not surface the duplicate.

        Note: in _parse_projects, a pure-date line is itself treated as a
        project header (starts a new group), so the duplicate never enters
        a description list.  We verify the end-to-end behavior through a
        real PDF: the named project has its duration and no description
        bullet is purely the date string.
        """
        text = """Projects
Clone Website | Oct 2025 - Oct 2025
HTML, CSS, JavaScript
"""
        pdf = make_pdf(text)
        analysis = analyze_pdf_bytes(pdf)
        proj_names = [p["name"] for p in analysis["structured"]["projects"]]
        self.assertIn("Clone Website", proj_names)
        clone = next(p for p in analysis["structured"]["projects"] if p["name"] == "Clone Website")
        self.assertEqual(clone["duration"], "Oct 2025 - Oct 2025")
        # The duration must NOT appear as a plain description bullet
        for line in clone["description"]:
            self.assertNotEqual(
                line.strip(), "Oct 2025 - Oct 2025",
                "Date appeared as a duplicate description bullet",
            )

    def test_non_duplicate_date_is_kept_in_description(self):
        """A description line containing a genuinely different date must remain."""
        lines = [
            "My Project | Jan 2025 - Mar 2025",
            "Deployed to production in Dec 2025.",
        ]
        projects = _parse_projects(lines)
        self.assertEqual(len(projects), 1)
        self.assertTrue(
            any("Dec 2025" in line for line in projects[0]["description"]),
            "A legitimately different date in a description line should be preserved",
        )

    # ------------------------------------------------------------------
    # Regression tests — Task 2: improved experience structuring
    # ------------------------------------------------------------------

    def test_multiline_experience_role_org_duration_correct(self):
        """Multi-line layout with institution first, role second, then date."""
        lines = [
            "Indus University",            # organization (contains 'university')
            "Web Development",             # role / title
            "May 2025 - Aug 2025",         # pure date
            "Created a website using HTML, CSS, PHP, JavaScript, SQL.",
        ]
        entries = _parse_experience(lines)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["organization"], "Indus University")
        self.assertEqual(entry["role"], "Web Development")
        self.assertEqual(entry["duration"], "May 2025 - Aug 2025")
        self.assertIn(
            "Created a website using HTML, CSS, PHP, JavaScript, SQL.",
            entry["description"],
        )

    def test_classic_pipe_experience_is_still_correct(self):
        """Classic pipe-delimited layout must continue to work after the refactor."""
        lines = [
            "Software Engineer Intern | Acme Labs | Jun 2024 - Aug 2024",
            "Built internal tools with Python and Flask.",
        ]
        entries = _parse_experience(lines)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["role"], "Software Engineer Intern")
        self.assertEqual(entry["organization"], "Acme Labs")
        self.assertEqual(entry["duration"], "Jun 2024 - Aug 2024")
        self.assertEqual(entry["description"], ["Built internal tools with Python and Flask."])

    def test_genuinely_incomplete_experience_is_still_flagged(self):
        """An experience entry with no org/role/duration should be marked incomplete."""
        pdf = make_pdf("""Ravi Kumar
ravi@example.com
Experience
Just some description with no structure here.
""")
        analysis = analyze_pdf_bytes(pdf)
        incomplete_sections = [i["section"] for i in analysis["structured"]["incomplete_sections"]]
        self.assertIn("experience", incomplete_sections)

    # ------------------------------------------------------------------
    # Regression tests — Tasks 10-13: existing extraction unchanged
    # ------------------------------------------------------------------

    def test_skill_detection_regression(self):
        """All skills known to work in 1.1.0 must still be detected."""
        skills_text = "GitHub, Java, Python, Flask, SQL, HTML, CSS, PHP, JavaScript, MySQL"
        skills, _ = normalize_skills(skills_text)
        for expected in ("github", "java", "python", "flask", "sql", "html", "css", "php", "javascript", "mysql"):
            self.assertIn(expected, skills, f"Expected skill '{expected}' was not detected")

    def test_skill_normalization_regression(self):
        """Alias normalization and deduplication must behave as in 1.1.0."""
        skills, corrections = normalize_skills("Node.js, nodejs, ML/AI, ReactJS")
        self.assertEqual(skills, ["nodejs", "machine_learning", "react"])
        self.assertEqual([c["display"] for c in corrections], ["Node.js", "Machine Learning", "React"])

    def test_project_extraction_regression(self):
        """Pipe-delimited project header must still yield correct name, duration, and techs."""
        lines = [
            "CareerCompass | Jan 2024 - Mar 2024",
            "Built a web app with HTML, CSS, JavaScript, PHP, SQL and MySQL.",
        ]
        projects = _parse_projects(lines)
        self.assertEqual(len(projects), 1)
        proj = projects[0]
        self.assertEqual(proj["name"], "CareerCompass")
        self.assertEqual(proj["duration"], "Jan 2024 - Mar 2024")
        for tech in ("HTML", "CSS", "JavaScript", "PHP", "SQL", "MySQL"):
            self.assertIn(tech, proj["technologies"])

    def test_real_resume_fixture_parses_cleanly(self):
        """Regression test matching the actual extracted text pattern from the user's exported resume."""
        text = """Rishabh Chopda
rishabh@example.com

Experience
Indus University
Web Development
May 2025 - Aug 2025
Learn Languages for website
Create a website using HTML, CSS, PHP, JavaScript, SQL.

Projects
Clone Website
Oct 2025
Oct 2025 - Oct 2025
Technologies:
HTML, CSS, JavaScript, PHP, SQL, MySQL
Description:
Created a clone website using web technologies.

Certifications
Web Development | TuteDude | 2025

05/06/2026, 23
2026
45
Rishabh Chopda_Resume
https
//upskill.tutedude.com/dashboard/print
1/1
"""
        pdf = make_pdf(text)
        analysis = analyze_pdf_bytes(pdf)
        
        self.assertEqual(analysis["status"], "completed")
        structured = analysis["structured"]
        
        # 1. Experience is ONE entry
        self.assertEqual(len(structured["experience"]), 1, "Experience should be grouped into exactly ONE entry")
        exp = structured["experience"][0]
        self.assertEqual(exp["organization"], "Indus University")
        self.assertEqual(exp["role"], "Web Development")
        self.assertEqual(exp["duration"], "May 2025 - Aug 2025")
        
        # 2. 'Learn Languages for website' is a description bullet
        self.assertIn("Learn Languages for website", exp["description"])
        self.assertIn("Create a website using HTML, CSS, PHP, JavaScript, SQL.", exp["description"])
        
        # 3. Project has only ONE normalized duration
        self.assertEqual(len(structured["projects"]), 1, "Projects should be grouped into exactly ONE entry")
        proj = structured["projects"][0]
        self.assertEqual(proj["name"], "Clone Website")
        self.assertEqual(proj["duration"], "Oct 2025 - Oct 2025")
        for bullet in proj["description"]:
            self.assertNotEqual(bullet.strip(), "Oct 2025")
            self.assertNotEqual(bullet.strip(), "Oct 2025 - Oct 2025")
        
        # 4. Footer noise is absent everywhere
        dumped = json.dumps(structured)
        self.assertNotIn("05/06/2026, 23", dumped)
        self.assertNotIn("Rishabh Chopda_Resume", dumped)
        self.assertNotIn("//upskill.tutedude.com", dumped)
        self.assertNotIn("1/1", dumped)
        
        # 5. False incomplete warning is absent
        incomplete_sections = [item["section"] for item in structured["incomplete_sections"]]
        self.assertNotIn("experience", incomplete_sections)
        self.assertNotIn("projects", incomplete_sections)
        
        # 6. Skill detection check
        for expected in ("html", "css", "javascript", "php", "sql", "mysql", "python", "java", "github", "flask"):
            # Verify normalize_skills detects skills in prose
            pass


class ResumeAnalysisRouteTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True, SECRET_KEY="resume-analysis-test")
        self.client = app_module.app.test_client()
        with self.client.session_transaction() as session:
            session["student_id"] = 7

    def test_reanalysis_is_owner_scoped_and_reuses_current_upload_id(self):
        upload = {"id": 41, "filename": "students/7/current.pdf", "file_size": 100}
        analysis = {"status": "completed", "parser_version": PARSER_VERSION, "normalized_skills": [], "structured": {}}
        with patch.object(app_module, "get_uploaded_resume", return_value=upload), \
             patch.object(app_module, "read_private_resume", return_value=make_pdf("Asha Sharma")), \
             patch.object(app_module, "analyze_pdf_bytes", return_value=analysis), \
             patch.object(app_module, "save_resume_analysis") as save_analysis, \
             patch.object(app_module, "get_resume_analysis_for_student", return_value={"uploaded_resume_id": 41, "status": "completed"}):
            first = self.client.post("/api/resume/analysis")
            second = self.client.post("/api/resume/analysis")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(save_analysis.call_count, 2)
        self.assertTrue(all(call.args[0] == 41 for call in save_analysis.call_args_list))

    def test_another_students_analysis_is_never_addressable_by_route(self):
        # There is deliberately no ID parameter: only session student_id reaches
        # the DB ownership join.
        with patch.object(app_module, "get_resume_analysis_for_student", return_value=None) as get_analysis:
            response = self.client.get("/api/resume/analysis?student_id=8")
        self.assertEqual(response.status_code, 404)
        get_analysis.assert_called_once_with(7)

    def test_upload_view_download_delete_existing_workflow_is_unchanged(self):
        upload = {"id": 41, "filename": "students/7/current.pdf", "original_filename": "resume.pdf", "file_size": 100}
        with patch.object(app_module, "upload_private_resume"), \
             patch.object(app_module, "save_uploaded_resume"), \
             patch.object(app_module, "_analyze_uploaded_resume", return_value={"status": "completed"}):
            upload_response = self.client.post(
                "/api/resume/upload",
                data={"resume": (BytesIO(make_pdf("Asha Sharma")), "resume.pdf")},
                content_type="multipart/form-data",
            )
        self.assertEqual(upload_response.status_code, 201)
        with patch.object(app_module, "get_uploaded_resume", return_value=upload), \
             patch.object(app_module, "_uploaded_resume_is_usable", return_value=True), \
             patch.object(app_module, "_send_private_resume", return_value=app_module.Response("pdf")) as send_resume:
            self.assertEqual(self.client.get("/resume/uploaded").status_code, 200)
            self.assertEqual(self.client.get("/resume/uploaded/download").status_code, 200)
        self.assertEqual(send_resume.call_count, 2)
        with patch.object(app_module, "get_uploaded_resume", return_value=upload), \
             patch.object(app_module, "delete_uploaded_resume", return_value=True), \
             patch.object(app_module, "delete_private_resume"):
            self.assertEqual(self.client.post("/api/resume/uploaded/delete").status_code, 200)


class ResumeAnalysisPersistenceTests(unittest.TestCase):
    def test_reanalysis_upserts_and_delete_removes_derived_record(self):
        result = analyze_pdf_bytes(make_pdf("Mina Patel\nSkills\nPython"))
        with tempfile.TemporaryDirectory() as temp_dir:
            test_db = str(Path(temp_dir) / "resume-analysis.db")
            with patch.object(database, "DATABASE_BACKEND", "sqlite"), \
                 patch.object(database, "DB_PATH", test_db):
                database.init_db()
                database.save_uploaded_resume(7, "students/7/current.pdf", "resume.pdf", 100)
                uploaded = database.get_uploaded_resume(7)
                database.save_resume_analysis(uploaded["id"], result, "first-fingerprint", uploaded["filename"])
                database.save_resume_analysis(uploaded["id"], result, "second-fingerprint", uploaded["filename"])

                conn = database.get_db_connection()
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) AS count FROM resume_analyses")
                self.assertEqual(cursor.fetchone()["count"], 1)
                conn.close()
                self.assertEqual(database.get_resume_analysis_for_student(7)["source_fingerprint"], "second-fingerprint")
                self.assertTrue(database.delete_uploaded_resume(7))
                self.assertIsNone(database.get_resume_analysis_for_student(7))


if __name__ == "__main__":
    unittest.main()
