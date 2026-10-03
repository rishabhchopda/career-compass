"""Intelligent Rejection Feedback Engine for CareerCompass.

Combines mandatory recruiter rejection remarks, authoritative Step 4 job matching,
and local hybrid NLP semantic analysis to produce grounded student guidance.
NO external AI/LLM APIs, NO raw text logging, NO fabricated credentials.
"""

from __future__ import annotations

import logging
from typing import Any

import database
from job_matching import compare_resume_to_job, extract_job_requirements
from resume_analysis import SKILL_TAXONOMY, normalize_skills
from resume_intelligence import analyze_semantic_relevance

logger = logging.getLogger("careercompass.feedback")


def generate_rejection_feedback_analysis(application_id: int, student_id: int) -> dict[str, Any]:
    """Generate structured, 3-part rejection feedback analysis for an application.

    Validates that application exists, belongs to student_id, and has status 'Rejected'.
    """
    application = database.get_application_by_id(application_id)
    if not application:
        return {"success": False, "error_code": "not_found", "message": "Application not found."}

    # Strict ownership check
    if int(application["student_id"]) != int(student_id):
        return {"success": False, "error_code": "unauthorized", "message": "Unauthorized access to application feedback."}

    if application["status"] != "Rejected":
        return {"success": False, "error_code": "not_rejected", "message": "Feedback is only available for rejected applications."}

    job_id = application["job_id"]
    job = database.get_job_details(job_id)
    if not job:
        return {"success": False, "error_code": "job_not_found", "message": "Associated job posting could not be found."}

    # Retrieve candidate's Step 3 resume analysis
    resume_analysis = database.get_resume_analysis_for_student(student_id)

    # 1. Recruiter Feedback Section (Exact recruiter remark)
    recruiter_remark = (application.get("rejection_remark") or "").strip()
    recruiter_feedback_section = {
        "rejection_remark": recruiter_remark or "No specific rejection reason provided.",
        "rejected_at": application.get("last_updated_at") or application.get("applied_at"),
    }

    # 2. CareerCompass Resume vs Job Analysis Section
    if resume_analysis and resume_analysis.get("status") == "completed":
        match_result = compare_resume_to_job(resume_analysis, job)
        semantic_result = analyze_semantic_relevance(resume_analysis, job)
    else:
        # Fallback if student has no completed resume analysis
        match_result = {
            "overall_match_percentage": 0,
            "heading": "Resume Analysis Required",
            "caption": "Upload a resume to analyze your match for this job.",
            "component_scores": {"skills": {"score": None}, "experience": {"score": None}, "education": {"score": None}, "projects": {"score": None}},
            "skills_breakdown": {"matched_required": [], "missing_required": [], "matched_preferred": [], "missing_preferred": [], "matched_unclassified": [], "unclassified_not_found": []},
            "experience_fit": {"status": "unavailable", "label": "No resume analysis available"},
            "education_fit": {"status": "unavailable", "label": "No resume analysis available"},
            "relevant_projects": [],
            "why_this_matches": "Upload and analyze your resume to view detailed match breakdown.",
            "improve_your_match": ["Upload your resume in the Resume section."],
        }
        semantic_result = {
            "semantic_analysis_available": False,
            "relevance_level": "Unavailable",
            "similarity_score": None,
            "method": "Unavailable",
        }

    analysis_section = {
        **match_result,
        "semantic_analysis": semantic_result,
    }

    # 3. Intelligent Improvement Suggestions Section
    suggestions: list[str] = []
    job_reqs = extract_job_requirements(job)
    missing_required = match_result["skills_breakdown"].get("missing_required") or []
    missing_preferred = match_result["skills_breakdown"].get("missing_preferred") or []
    exp_fit = match_result.get("experience_fit") or {}
    edu_fit = match_result.get("education_fit") or {}

    # Check recruiter remark for keyword alignment with missing skills
    remark_lowered = recruiter_remark.casefold()
    remark_skills, _ = normalize_skills(recruiter_remark) if recruiter_remark else ([], [])

    if missing_required:
        for sk in missing_required[:3]:
            if any(s in remark_lowered for s in SKILL_TAXONOMY.get(sk.lower(), {}).get("aliases", [])):
                suggestions.append(f"The recruiter feedback mentions {sk}. Consider gaining experience with {sk} if you want to target similar roles.")
            else:
                suggestions.append(f"Consider gaining hands-on experience with required skill '{sk}' to strengthen your profile.")

    if missing_preferred and len(suggestions) < 3:
        for sk in missing_preferred[:2]:
            suggestions.append(f"Highlight preferred skill '{sk}' in your resume if you have relevant experience.")

    if exp_fit.get("status") == "unverified":
        suggestions.append("Ensure your experience dates and organization details are formatted clearly in your resume.")

    if edu_fit.get("status") == "unverified":
        suggestions.append("Clarify your degree and major field of study in the Education section of your resume.")

    if "project" in remark_lowered or "portfolio" in remark_lowered:
        suggestions.append("Consider building or highlighting a project that demonstrates hands-on implementation of the core job skills.")

    if not suggestions:
        suggestions.append("Your resume aligns well with core job requirements. Consider tailoring your experience descriptions for similar postings.")

    return {
        "success": True,
        "application_id": application_id,
        "job_title": job.get("title"),
        "company_name": application.get("company_name") or job.get("company_name", "Company"),
        "status": application["status"],
        "recruiter_feedback": recruiter_feedback_section,
        "resume_vs_job_analysis": analysis_section,
        "intelligent_suggestions": suggestions[:5],
    }
