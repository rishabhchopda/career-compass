"""Deterministic, rule-based Resume ↔ Job Matching for CareerCompass.

Parses job requirements, evaluates candidate resume structured data against the job,
and calculates reproducible match percentages with explainable component breakdowns.
NO external AI/LLM APIs, NO OpenAI API, NO persistent match table, NO random scoring.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from resume_analysis import SKILL_TAXONOMY, normalize_skills

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

REQUIRED_INDICATORS_RE = re.compile(
    r"\b(?:required|must have|mandatory|essential|minimum requirement|should have|qualifications?|requirements?)\b",
    re.I,
)
PREFERRED_INDICATORS_RE = re.compile(
    r"\b(?:preferred|nice to have|bonus|plus|optional|desirable|good to have)\b",
    re.I,
)

DEGREE_TERMS_RE = re.compile(
    r"\b(?:b\.?tech|b\.?e\.?|b\.?s\.?|b\.?sc\.?|m\.?tech|m\.?e\.?|m\.?s\.?|m\.?sc\.?|ph\.?d|bachelor(?:'s)?|master(?:'s)?|doctorate|diploma)\b",
    re.I,
)
FIELD_TERMS_RE = re.compile(
    r"\b(?:computer science|information technology|software engineering|data science|artificial intelligence|electrical engineering|electronics|it|cs)\b",
    re.I,
)

EXP_YEARS_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:\+|\s*-\s*\d+)?\s*(?:years?|yrs?)|freshers?|0\s*years?",
    re.I,
)


def extract_job_requirements(job: dict[str, Any]) -> dict[str, Any]:
    """Extract structured skills, experience, and education requirements from job record."""
    skills_text = (job.get("skills") or "").strip()
    desc_text = (job.get("description") or "").strip()
    title_text = (job.get("title") or "").strip()
    exp_text = (job.get("experience") or "").strip()

    combined_text = f"{title_text}\n{skills_text}\n{desc_text}".strip()

    # Extract all normalized skills found anywhere in job text
    all_normalized_skills, _ = normalize_skills(combined_text)

    # Check skills in title and skills field
    title_skills, _ = normalize_skills(title_text) if title_text else ([], [])
    skills_field_normalized, _ = normalize_skills(skills_text) if skills_text else ([], [])
    core_job_skills = set(title_skills + skills_field_normalized)

    required_skills: list[str] = []
    preferred_skills: list[str] = []
    unclassified_skills: list[str] = []

    lines = [ln.strip() for ln in combined_text.splitlines() if ln.strip()]

    for skill_id in all_normalized_skills:
        aliases = SKILL_TAXONOMY[skill_id]["aliases"]
        is_req = False
        is_pref = False

        for line in lines:
            line_lowered = line.casefold()
            has_alias = any(
                re.search(r"(?<![a-z0-9])" + re.escape(al.casefold()) + r"(?![a-z0-9])", line_lowered)
                for al in aliases
            )
            if has_alias:
                if PREFERRED_INDICATORS_RE.search(line):
                    is_pref = True
                elif REQUIRED_INDICATORS_RE.search(line):
                    is_req = True

        if is_pref and not is_req and skill_id not in core_job_skills:
            preferred_skills.append(skill_id)
        elif is_req or skill_id in core_job_skills:
            required_skills.append(skill_id)
        else:
            unclassified_skills.append(skill_id)

    # Extract experience requirement
    exp_search_text = f"{exp_text} {desc_text}".strip()
    required_years: float | None = None
    if exp_search_text:
        exp_match = EXP_YEARS_RE.search(exp_search_text)
        if exp_match:
            matched_str = exp_match.group(0).casefold()
            if "fresher" in matched_str or "0" in matched_str:
                required_years = 0.0
            elif exp_match.group(1):
                try:
                    required_years = float(exp_match.group(1))
                except ValueError:
                    required_years = None

    # Extract education requirement
    education_req: dict[str, Any] | None = None
    deg_match = DEGREE_TERMS_RE.search(combined_text)
    field_match = FIELD_TERMS_RE.search(combined_text)
    if deg_match or field_match:
        education_req = {
            "degree": deg_match.group(0) if deg_match else None,
            "field": field_match.group(0) if field_match else None,
        }

    return {
        "required_skills": required_skills,
        "preferred_skills": preferred_skills,
        "unclassified_skills": unclassified_skills,
        "all_job_skills": all_normalized_skills,
        "required_years": required_years,
        "education_req": education_req,
    }


def _parse_date_to_value(date_str: str, is_end: bool = False) -> float | None:
    """Convert a single date string (e.g. 'May 2025', '2023', 'Present') to float year.

    For start date of month m in year: year + (m - 1) / 12.0
    For end date of month m in year: year + m / 12.0
    """
    clean = date_str.strip().casefold()
    if not clean:
        return None
    if clean in ("present", "current", "now", "ongoing"):
        now = datetime.now()
        return round(now.year + (now.month / 12.0), 4)

    parts = re.split(r"[\s/,.-]+", clean)
    year = None
    month = 12 if is_end else 1

    for part in parts:
        if part.isdigit() and len(part) == 4:
            year = int(part)
        elif part in MONTH_MAP:
            month = MONTH_MAP[part]

    if year is not None:
        if is_end:
            return round(year + (month / 12.0), 4)
        else:
            return round(year + ((month - 1) / 12.0), 4)
    return None


def calculate_candidate_experience_years(experience_entries: list[dict[str, Any]]) -> float:
    """Calculate total candidate experience in years by merging overlapping date intervals.

    Entries without verifiable dates are ignored for the numeric total.
    Overlapping periods are merged so multi-job candidates aren't double-counted.
    """
    intervals: list[tuple[float, float]] = []

    for entry in experience_entries:
        duration_str = entry.get("duration") or entry.get("dates") or ""
        if not duration_str and entry.get("description"):
            # Check description lines for date range
            for line in entry["description"]:
                if isinstance(line, str) and ("-" in line or "–" in line or "—" in line or "to" in line):
                    duration_str = line
                    break

        if not duration_str:
            continue

        parts = re.split(r"\s*(?:-|–|—|\bto\b)\s*", duration_str, maxsplit=1)
        if len(parts) == 2:
            start_val = _parse_date_to_value(parts[0], is_end=False)
            end_val = _parse_date_to_value(parts[1], is_end=True)
            if start_val is not None and end_val is not None and end_val >= start_val:
                intervals.append((start_val, end_val))
        elif len(parts) == 1:
            start_val = _parse_date_to_value(parts[0], is_end=False)
            end_val = _parse_date_to_value(parts[0], is_end=True)
            if start_val is not None and end_val is not None:
                intervals.append((start_val, end_val))

    if not intervals:
        return 0.0

    # Merge overlapping intervals
    intervals.sort(key=lambda item: item[0])
    merged: list[tuple[float, float]] = []

    for start, end in intervals:
        if not merged:
            merged.append((start, end))
        else:
            prev_start, prev_end = merged[-1]
            if start <= prev_end:
                merged[-1] = (prev_start, max(prev_end, end))
            else:
                merged.append((start, end))

    total_years = sum(end - start for start, end in merged)
    return round(total_years, 2)


def evaluate_experience_fit(candidate_years: float, required_years: float | None) -> dict[str, Any]:
    """Evaluate experience requirement fit strictly distinguishing satisfied/unverified/unavailable."""
    if required_years is None:
        return {
            "status": "unavailable",
            "label": "No explicit experience requirement",
            "score": None,
            "candidate_years": candidate_years,
            "required_years": None,
        }

    if required_years == 0.0:
        return {
            "status": "satisfied",
            "label": "Experience requirement satisfied (Freshers / 0 yrs required)",
            "score": 100.0,
            "candidate_years": candidate_years,
            "required_years": 0.0,
        }

    if candidate_years >= required_years:
        return {
            "status": "satisfied",
            "label": f"Experience requirement satisfied ({candidate_years} yrs verified)",
            "score": 100.0,
            "candidate_years": candidate_years,
            "required_years": required_years,
        }

    score = round((candidate_years / required_years) * 100.0, 1) if required_years > 0 else 0.0
    return {
        "status": "unverified",
        "label": f"Available resume evidence ({candidate_years} yrs) does not clearly establish {required_years} yrs.",
        "score": score,
        "candidate_years": candidate_years,
        "required_years": required_years,
    }


def evaluate_education_fit(education_entries: list[dict[str, Any]], edu_req: dict[str, Any] | None) -> dict[str, Any]:
    """Evaluate education requirement fit strictly distinguishing satisfied/unverified/unavailable."""
    if not edu_req or (not edu_req.get("degree") and not edu_req.get("field")):
        return {
            "status": "unavailable",
            "label": "No explicit education requirement",
            "score": None,
        }

    req_deg = (edu_req.get("degree") or "").casefold()
    req_field = (edu_req.get("field") or "").casefold()

    if not education_entries:
        return {
            "status": "unverified",
            "label": "Required education could not be verified from resume",
            "score": 0.0,
        }

    satisfied = False
    for entry in education_entries:
        deg = (entry.get("degree") or "").casefold()
        inst = (entry.get("institution") or "").casefold()
        field = (entry.get("field") or "").casefold()
        joined = f"{deg} {inst} {field}".strip()

        if req_deg and req_deg in joined:
            satisfied = True
            break
        if req_field and req_field in joined:
            satisfied = True
            break
        if DEGREE_TERMS_RE.search(joined):
            satisfied = True
            break

    if satisfied:
        return {
            "status": "satisfied",
            "label": "Education requirement satisfied",
            "score": 100.0,
        }

    return {
        "status": "unverified",
        "label": "Required education could not be verified from resume",
        "score": 0.0,
    }


def find_relevant_projects(
    project_entries: list[dict[str, Any]],
    matched_skills: list[str],
) -> tuple[list[dict[str, Any]], float | None]:
    """Find projects matching job skills and return projects list with score.

    Returns score=None when candidate has no projects section in resume.
    """
    if not project_entries:
        return [], None

    relevant_projects: list[dict[str, Any]] = []

    for proj in project_entries:
        p_name = proj.get("name") or "Project"
        p_techs = proj.get("technologies") or []
        p_desc = " ".join(proj.get("description") or [])
        p_text = f"{p_name} {' '.join(p_techs)} {p_desc}".casefold()

        # Check matched skills in project
        proj_matched_skills: list[str] = []
        for skill_id in matched_skills:
            aliases = SKILL_TAXONOMY[skill_id]["aliases"]
            display_name = SKILL_TAXONOMY[skill_id]["display"]
            if any(
                re.search(r"(?<![a-z0-9])" + re.escape(al.casefold()) + r"(?![a-z0-9])", p_text)
                for al in aliases
            ):
                if display_name not in proj_matched_skills:
                    proj_matched_skills.append(display_name)

        if proj_matched_skills:
            relevant_projects.append({
                "name": p_name,
                "duration": proj.get("duration"),
                "matched_skills": proj_matched_skills,
                "technologies": p_techs,
            })

    if len(relevant_projects) >= 2:
        score = 100.0
    elif len(relevant_projects) == 1:
        score = 75.0
    else:
        score = 25.0

    return relevant_projects, score


def compare_resume_to_job(resume_analysis: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    """Compare candidate resume_analysis against a job and produce a reproducible match score.

    Transparently redistributes weight for unavailable requirements.
    Uses exact canonical IDs for skills to prevent false positives (Java vs JS, SQL vs MySQL).
    """
    extracted_data = resume_analysis.get("extracted_data") or {}
    candidate_skills = set(resume_analysis.get("normalized_skills") or [])

    job_reqs = extract_job_requirements(job)
    req_skills = job_reqs["required_skills"]
    pref_skills = job_reqs["preferred_skills"]
    unclass_skills = job_reqs["unclassified_skills"]
    all_job_skills = job_reqs["all_job_skills"]

    # Skill matching
    matched_required = [s for s in req_skills if s in candidate_skills]
    missing_required = [s for s in req_skills if s not in candidate_skills]

    matched_preferred = [s for s in pref_skills if s in candidate_skills]
    missing_preferred = [s for s in pref_skills if s not in candidate_skills]

    matched_unclassified = [s for s in unclass_skills if s in candidate_skills]
    unclassified_not_found = [s for s in unclass_skills if s not in candidate_skills]

    matched_all = list(set(matched_required + matched_preferred + matched_unclassified))

    # Skills component score
    skills_score: float | None = None
    if req_skills:
        skills_score = round((len(matched_required) / len(req_skills)) * 100.0, 1)
    elif unclass_skills:
        skills_score = round((len(matched_unclassified) / len(unclass_skills)) * 100.0, 1)
    elif all_job_skills:
        matched_count = len([s for s in all_job_skills if s in candidate_skills])
        skills_score = round((matched_count / len(all_job_skills)) * 100.0, 1)

    # Experience evaluation
    candidate_exp_entries = extracted_data.get("experience") or []
    candidate_years = calculate_candidate_experience_years(candidate_exp_entries)
    exp_fit = evaluate_experience_fit(candidate_years, job_reqs["required_years"])

    # Education evaluation
    candidate_edu_entries = extracted_data.get("education") or []
    edu_fit = evaluate_education_fit(candidate_edu_entries, job_reqs["education_req"])

    # Project evaluation
    candidate_proj_entries = extracted_data.get("projects") or []
    relevant_projects, proj_score = find_relevant_projects(candidate_proj_entries, matched_all)

    # Base component weights
    base_weights = {
        "skills": 60.0,
        "experience": 20.0,
        "education": 10.0,
        "projects": 10.0,
    }

    scores = {
        "skills": skills_score,
        "experience": exp_fit["score"],
        "education": edu_fit["score"],
        "projects": proj_score,
    }

    # Weight redistribution for unavailable components
    active_weights = {k: v for k, v in base_weights.items() if scores[k] is not None}
    total_active_weight = sum(active_weights.values())

    if total_active_weight > 0:
        normalized_weights = {k: v / total_active_weight for k, v in active_weights.items()}
        weighted_score = sum(scores[k] * normalized_weights[k] for k in active_weights)
        overall_match_percentage = int(round(weighted_score))
    else:
        normalized_weights = {}
        overall_match_percentage = 0

    # Display names
    matched_required_display = [SKILL_TAXONOMY[s]["display"] for s in matched_required]
    missing_required_display = [SKILL_TAXONOMY[s]["display"] for s in missing_required]
    matched_preferred_display = [SKILL_TAXONOMY[s]["display"] for s in matched_preferred]
    missing_preferred_display = [SKILL_TAXONOMY[s]["display"] for s in missing_preferred]
    matched_unclassified_display = [SKILL_TAXONOMY[s]["display"] for s in matched_unclassified]
    unclassified_not_found_display = [SKILL_TAXONOMY[s]["display"] for s in unclassified_not_found]

    # Synthesize "Why this matches"
    why_factors = []
    if matched_required_display:
        why_factors.append(f"Matching key required skills: {', '.join(matched_required_display[:4])}")
    elif matched_all:
        matched_displays = [SKILL_TAXONOMY[s]["display"] for s in matched_all[:4]]
        why_factors.append(f"Matching skills: {', '.join(matched_displays)}")

    if exp_fit["status"] == "satisfied":
        why_factors.append(exp_fit["label"])
    if edu_fit["status"] == "satisfied":
        why_factors.append("Education requirement satisfied")
    if relevant_projects:
        why_factors.append(f"{len(relevant_projects)} relevant project(s) matching job skills")

    why_this_matches = ". ".join(why_factors) + "." if why_factors else "Basic match evaluation completed."

    # Synthesize "Improve your match"
    improve_tips = []
    if missing_required_display:
        improve_tips.append(f"Add experience or projects featuring missing required skills: {', '.join(missing_required_display[:3])}.")
    if missing_preferred_display:
        improve_tips.append(f"Highlight preferred skills if applicable: {', '.join(missing_preferred_display[:3])}.")
    if exp_fit["status"] == "unverified":
        improve_tips.append(f"Clarify experience dates to verify required {exp_fit['required_years']} year(s).")
    if edu_fit["status"] == "unverified":
        improve_tips.append("Ensure your degree and field of study are clearly formatted in your resume.")

    if not improve_tips:
        improve_tips.append("Your resume provides strong coverage for the key requirements of this job posting.")

    return {
        "overall_match_percentage": overall_match_percentage,
        "heading": f"{overall_match_percentage}% Resume Match",
        "caption": "Based on skills, experience, education and projects found in your resume.",
        "component_scores": {
            "skills": {"score": skills_score, "weight_percentage": round(normalized_weights.get("skills", 0) * 100, 1)},
            "experience": {"score": exp_fit["score"], "weight_percentage": round(normalized_weights.get("experience", 0) * 100, 1)},
            "education": {"score": edu_fit["score"], "weight_percentage": round(normalized_weights.get("education", 0) * 100, 1)},
            "projects": {"score": proj_score, "weight_percentage": round(normalized_weights.get("projects", 0) * 100, 1)},
        },
        "skills_breakdown": {
            "matched_required": matched_required_display,
            "missing_required": missing_required_display,
            "matched_preferred": matched_preferred_display,
            "missing_preferred": missing_preferred_display,
            "matched_unclassified": matched_unclassified_display,
            "unclassified_not_found": unclassified_not_found_display,
        },
        "experience_fit": exp_fit,
        "education_fit": edu_fit,
        "relevant_projects": relevant_projects,
        "why_this_matches": why_this_matches,
        "improve_your_match": improve_tips,
    }


def calculate_hybrid_job_match(resume_analysis: dict[str, Any], job: dict[str, Any], resume_embedding=None,
                               semantic_model=None, performance=None) -> dict[str, Any]:
    """Calculate hybrid Job Match combining Step 4 deterministic matching and local ML semantic similarity.

    Base Weights:
      - Required Skills Match: 45.0%
      - Semantic Resume <-> Job Relevance: 20.0%
      - Experience Fit: 15.0%
      - Education Fit: 10.0%
      - Project Relevance: 10.0%

    Transparently redistributes weight if any component (e.g. experience/education requirement) is unavailable.
    Falls back gracefully to pure Step 4 deterministic matching if ML model is unavailable.
    """
    import time
    deterministic_started = time.perf_counter()
    base_match = compare_resume_to_job(resume_analysis, job)
    if performance is not None:
        performance["deterministic_matching_seconds"] = (
            performance.get("deterministic_matching_seconds", 0.0)
            + time.perf_counter() - deterministic_started
        )

    # Calculate semantic similarity
    semantic_score_pct: float | None = None
    semantic_info = {"semantic_analysis_available": False, "relevance_level": "Unavailable"}
    try:
        from resume_intelligence import analyze_semantic_relevance
        semantic_started = time.perf_counter()
        semantic_info = analyze_semantic_relevance(
            resume_analysis, job, resume_embedding=resume_embedding,
            model=semantic_model, performance=performance,
        )
        if performance is not None:
            performance["semantic_calculation_seconds"] = (
                performance.get("semantic_calculation_seconds", 0.0)
                + time.perf_counter() - semantic_started
            )
        if semantic_info.get("semantic_analysis_available") and semantic_info.get("similarity_score") is not None:
            semantic_score_pct = round(float(semantic_info["similarity_score"]) * 100.0, 1)
    except Exception:
        semantic_score_pct = None

    # Base Component weights
    base_weights = {
        "skills": 45.0,
        "semantic": 20.0,
        "experience": 15.0,
        "education": 10.0,
        "projects": 10.0,
    }

    comp = base_match.get("component_scores", {})
    scores = {
        "skills": comp.get("skills", {}).get("score"),
        "semantic": semantic_score_pct,
        "experience": comp.get("experience", {}).get("score"),
        "education": comp.get("education", {}).get("score"),
        "projects": comp.get("projects", {}).get("score"),
    }

    active_weights = {k: v for k, v in base_weights.items() if scores[k] is not None}
    total_active_weight = sum(active_weights.values())

    if total_active_weight > 0:
        normalized_weights = {k: v / total_active_weight for k, v in active_weights.items()}
        weighted_score = sum(scores[k] * normalized_weights[k] for k in active_weights)
        overall_pct = int(round(weighted_score))
    else:
        normalized_weights = {}
        overall_pct = 0

    overall_pct = max(0, min(100, overall_pct))

    return {
        **base_match,
        "overall_match_percentage": overall_pct,
        "heading": f"{overall_pct}% Match",
        "semantic_relevance": semantic_info,
        "hybrid_component_scores": {
            "skills": {"score": scores["skills"], "weight_percentage": round(normalized_weights.get("skills", 0) * 100, 1)},
            "semantic": {"score": scores["semantic"], "weight_percentage": round(normalized_weights.get("semantic", 0) * 100, 1)},
            "experience": {"score": scores["experience"], "weight_percentage": round(normalized_weights.get("experience", 0) * 100, 1)},
            "education": {"score": scores["education"], "weight_percentage": round(normalized_weights.get("education", 0) * 100, 1)},
            "projects": {"score": scores["projects"], "weight_percentage": round(normalized_weights.get("projects", 0) * 100, 1)},
        },
    }
