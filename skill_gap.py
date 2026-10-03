"""Skill Gap Analysis Engine for CareerCompass.

Calculates skill gaps between a student's active uploaded resume and active job postings.
Determines current resume skills, required job skills, priority skills to build,
and skills where the student already excels.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from resume_analysis import SKILL_TAXONOMY, normalize_skills
from job_matching import extract_job_requirements


def _calculate_resume_evidence_scores(resume_analysis: dict[str, Any]) -> dict[str, int]:
    """
    Calculate dynamic resume evidence scores (0 to 100) for each skill present in the resume.
    
    Evidence formula:
    - Base score for skill detected in normalized_skills: 40 pts
    - Additional score if present in explicit skills section: +30 pts
    - Additional score if present in work experience section: +20 pts
    - Additional score if present in projects section: +10 pts
    - Total capped at 100 pts.
    - Skills absent from active resume evidence strictly receive 0 pts.
    """
    evidence_scores: dict[str, int] = {}
    if not resume_analysis:
        return evidence_scores

    norm_skills = set(resume_analysis.get("normalized_skills") or [])
    structured = resume_analysis.get("structured") or {}

    # Extract raw text from sections for evidence check
    skills_sec_text = " ".join(structured.get("skills") or []) if isinstance(structured.get("skills"), list) else ""
    exp_entries = structured.get("experience") or []
    exp_sec_text = " ".join(
        f"{e.get('role', '')} {e.get('organization', '')} {' '.join(e.get('description', []))}"
        for e in exp_entries if isinstance(e, dict)
    )
    proj_entries = structured.get("projects") or []
    proj_sec_text = " ".join(
        f"{p.get('name', '')} {' '.join(p.get('technologies', []))} {' '.join(p.get('description', []))}"
        for p in proj_entries if isinstance(p, dict)
    )

    skills_sec_detected, _ = normalize_skills(skills_sec_text) if skills_sec_text else ([], [])
    exp_sec_detected, _ = normalize_skills(exp_sec_text) if exp_sec_text else ([], [])
    proj_sec_detected, _ = normalize_skills(proj_sec_text) if proj_sec_text else ([], [])

    all_detected = norm_skills.union(skills_sec_detected, exp_sec_detected, proj_sec_detected)

    for skill_id in all_detected:
        if skill_id not in SKILL_TAXONOMY:
            continue
        score = 40  # base score for appearing in active resume
        if skill_id in skills_sec_detected:
            score += 30
        if skill_id in exp_sec_detected:
            score += 20
        if skill_id in proj_sec_detected:
            score += 10
        evidence_scores[skill_id] = min(100, score)

    return evidence_scores


def calculate_skill_gap(
    resume_analysis: dict[str, Any] | None,
    jobs: Sequence[dict[str, Any]] | None,
    target_role: str | None = None
) -> dict[str, Any]:
    """
    Primary Skill Gap calculation function.
    
    Data Flow:
    1. Active Resume Analysis -> Current Resume Skills & Evidence Scores (0-100)
    2. Active Jobs -> Required & Preferred Job Skills
    3. Calculate Job Requirement Level (0-100) based on job demand frequency & required/preferred status
    4. Derived Skill Gap = Required Level - Resume Evidence (when Required > Evidence)
    5. Priority Skills to Build = Skills with highest positive gap
    6. You Already Excel = Skills where Resume Evidence >= Required Level
    """
    if not resume_analysis or resume_analysis.get("status") != "completed":
        return {
            "has_resume": False,
            "has_relevant_jobs": False,
            "target_role": target_role or "Target Roles",
            "current_skills": [],
            "required_skills": [],
            "missing_skills": [],
            "skill_comparison": [],
            "skill_priorities": [],
            "you_already_excel": [],
            "coverage_percentage": 0,
            "relevant_jobs_count": 0,
        }

    # Extract resume evidence scores
    resume_evidence_map = _calculate_resume_evidence_scores(resume_analysis)

    # NOTE: get_jobs_for_students() already guarantees only Active jobs
    # (WHERE j.status = 'Active'). We do NOT re-filter here to avoid
    # accidentally dropping valid jobs due to case differences ('Active' vs 'active').
    # We only discard completely empty/None entries.
    active_jobs = [j for j in (jobs or []) if j]

    if not active_jobs:
        current_skills_display = [
            SKILL_TAXONOMY[s]["display"] for s in resume_evidence_map if s in SKILL_TAXONOMY
        ]
        return {
            "has_resume": True,
            "has_relevant_jobs": False,
            "target_role": target_role or "Target Roles",
            "current_skills": current_skills_display,
            "required_skills": [],
            "missing_skills": [],
            "skill_comparison": [],
            "skill_priorities": [],
            "you_already_excel": [],
            "coverage_percentage": 0,
            "relevant_jobs_count": 0,
        }

    # Aggregate job demand for skills across all provided active jobs.
    # extract_job_requirements() uses the job's 'title', 'skills', 'description',
    # and 'experience' fields — all present in the rows from get_jobs_for_students().
    job_count = len(active_jobs)
    skill_demand_weights: dict[str, float] = {}
    skill_job_appearances: dict[str, int] = {}
    skill_is_required_map: dict[str, bool] = {}

    for job in active_jobs:
        # DatabaseRow is a dict subclass so dict() works, but we call dict()
        # explicitly to ensure plain dict semantics for extract_job_requirements.
        try:
            job_dict = dict(job)
        except (TypeError, ValueError):
            job_dict = job  # fallback: use as-is if conversion fails

        reqs = extract_job_requirements(job_dict)
        req_skills = reqs.get("required_skills") or []
        pref_skills = reqs.get("preferred_skills") or []
        unclass_skills = reqs.get("unclassified_skills") or []

        seen_in_job = set()
        for sk in req_skills:
            if sk in SKILL_TAXONOMY:
                skill_demand_weights[sk] = skill_demand_weights.get(sk, 0.0) + 1.0
                skill_is_required_map[sk] = True
                seen_in_job.add(sk)

        for sk in pref_skills:
            if sk in SKILL_TAXONOMY:
                skill_demand_weights[sk] = skill_demand_weights.get(sk, 0.0) + 0.6
                seen_in_job.add(sk)

        for sk in unclass_skills:
            if sk in SKILL_TAXONOMY:
                skill_demand_weights[sk] = skill_demand_weights.get(sk, 0.0) + 0.4
                seen_in_job.add(sk)

        for sk in seen_in_job:
            skill_job_appearances[sk] = skill_job_appearances.get(sk, 0) + 1

    if not skill_demand_weights:
        current_skills_display = [
            SKILL_TAXONOMY[s]["display"] for s in resume_evidence_map if s in SKILL_TAXONOMY
        ]
        return {
            "has_resume": True,
            "has_relevant_jobs": False,
            "target_role": target_role or "Target Roles",
            "current_skills": current_skills_display,
            "required_skills": [],
            "missing_skills": [],
            "skill_comparison": [],
            "skill_priorities": [],
            "you_already_excel": [],
            "coverage_percentage": 0,
            "relevant_jobs_count": job_count,
        }

    # Derive Required Level (30 to 95) for each job skill
    max_weight = max(skill_demand_weights.values()) if skill_demand_weights else 1.0

    skill_metrics: list[dict[str, Any]] = []

    # Process all skills that appear in relevant jobs or student resume
    all_evaluated_skills = set(skill_demand_weights.keys()).union(resume_evidence_map.keys())

    for skill_id in all_evaluated_skills:
        if skill_id not in SKILL_TAXONOMY:
            continue

        display_name = SKILL_TAXONOMY[skill_id]["display"]
        evidence_score = resume_evidence_map.get(skill_id, 0)

        weight = skill_demand_weights.get(skill_id, 0.0)
        if weight > 0:
            freq_ratio = weight / max_weight
            # Scale required score between 50 and 95 based on demand
            required_score = min(95, max(50, round(50 + 45 * freq_ratio)))
        else:
            # Skill is in resume but not demanded in current active jobs
            required_score = 0

        gap = max(0, required_score - evidence_score)

        skill_metrics.append({
            "skill_id": skill_id,
            "skill_name": display_name,
            "resume_evidence": evidence_score,
            "required_score": required_score,
            "gap": gap,
            "job_appearances": skill_job_appearances.get(skill_id, 0),
            "is_required": skill_is_required_map.get(skill_id, False),
        })

    # Separate into Priorities, Comparison, and You Already Excel
    # Priority Skills: Required > Evidence (gap > 0) AND required_score > 0
    priority_skills_raw = [m for m in skill_metrics if m["gap"] > 0 and m["required_score"] > 0]
    # Sort priority skills by gap descending, then by required_score descending
    priority_skills_raw.sort(key=lambda m: (m["gap"], m["required_score"], m["job_appearances"]), reverse=True)

    skill_priorities = [
        {
            "skill_name": m["skill_name"],
            "gap_pts": -m["gap"],
            "resume_evidence": m["resume_evidence"],
            "required_score": m["required_score"],
        }
        for m in priority_skills_raw
    ]

    # You Already Excel: resume_evidence >= required_score AND resume_evidence > 0
    excel_raw = [m for m in skill_metrics if m["resume_evidence"] > 0 and m["resume_evidence"] >= m["required_score"]]
    excel_raw.sort(key=lambda m: m["resume_evidence"], reverse=True)

    you_already_excel = [
        {
            "skill_name": m["skill_name"],
            "resume_evidence": m["resume_evidence"],
            "required_score": m["required_score"],
        }
        for m in excel_raw
    ]

    # Skills Comparison: Combine top priority skills and top excel skills for balanced visual chart
    # Order for chart: sort by required_score descending or priority
    chart_skills_raw = [m for m in skill_metrics if m["required_score"] > 0 or m["resume_evidence"] > 0]
    chart_skills_raw.sort(key=lambda m: (m["required_score"], m["resume_evidence"]), reverse=True)

    skill_comparison = [
        {
            "skill_name": m["skill_name"],
            "resume_evidence": m["resume_evidence"],
            "required_score": m["required_score"],
        }
        for m in chart_skills_raw[:10]  # Show up to top 10 relevant skills on chart
    ]

    # Coverage percentage: ratio of required skills covered by resume
    job_required_skills = [m for m in skill_metrics if m["required_score"] > 0]
    if job_required_skills:
        covered_count = sum(1 for m in job_required_skills if m["resume_evidence"] >= m["required_score"])
        coverage_pct = round((covered_count / len(job_required_skills)) * 100)
    else:
        coverage_pct = 100

    current_skills_display = [
        SKILL_TAXONOMY[s]["display"] for s in resume_evidence_map if s in SKILL_TAXONOMY
    ]
    required_skills_display = [
        m["skill_name"] for m in job_required_skills
    ]
    missing_skills_display = [
        m["skill_name"] for m in priority_skills_raw
    ]

    # Determine display target role
    display_role = target_role or "Target Roles"
    if not target_role and active_jobs:
        # Use title of top job or most common title if available
        first_title = active_jobs[0].get("title")
        if first_title:
            display_role = first_title

    return {
        "has_resume": True,
        "has_relevant_jobs": True,
        "target_role": display_role,
        "current_skills": current_skills_display,
        "required_skills": required_skills_display,
        "missing_skills": missing_skills_display,
        "skill_comparison": skill_comparison,
        "skill_priorities": skill_priorities,
        "you_already_excel": you_already_excel,
        "coverage_percentage": coverage_pct,
        "relevant_jobs_count": job_count,
    }
