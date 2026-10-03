"""
Resume AI Analysis & Diagnostic Scoring Engine for CareerCompass.

Computes explainable sub-scores (ATS Compatibility, Keyword Density,
Content Quality, Impact Statements, Formatting) and non-fabricated
improvement suggestions derived from PyMuPDF rule-based parsing,
taxonomy skill detection, and optional Step 4 target job matching.
"""

from __future__ import annotations

import re
from typing import Any, Optional


ACTION_VERBS_RE = re.compile(
    r"\b(?:led|architected|developed|engineered|reduced|delivered|automated|optimized|created|built|managed|designed|implemented|spearheaded|increased|improved|transformed|launched|generated|orchestrated|established|accelerated|maximized|minimized|standardized|solved|implemented|deployed|configured)\b",
    re.IGNORECASE,
)

METRIC_PATTERNS_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?%\b|\$\s*\d+(?:\,\d+)*(?:\.\d+)?|\b\d+\+\s*(?:users|clients|requests|customers|services|projects|teams|million|k|M|B)?\b|\b\d+x\b|\bincreased\s+by\b|\breduced\s+by\b|\bsaved\b)",
    re.IGNORECASE,
)

TABLE_OR_COLUMN_NOISE_RE = re.compile(r"(?:[|\t]{2,}|(?:\s{4,}[^\n]+){2,})")


def compute_ats_compatibility(structured: dict[str, Any], raw_text: str = "") -> dict[str, Any]:
    score = 100
    deductions = []

    if structured.get("missing_fields"):
        missing = structured["missing_fields"]
        score -= len(missing) * 8
        deductions.append(f"Missing essential contact fields: {', '.join(missing)}")

    missing_sections = structured.get("missing_sections", [])
    if "skills" in missing_sections:
        score -= 15
        deductions.append("Skills section missing or unparsed by standard ATS criteria.")
    if "education" in missing_sections:
        score -= 12
        deductions.append("Education section missing standard degree/institution headers.")
    if "experience" in missing_sections:
        score -= 15
        deductions.append("Work/Experience section missing standard title/company headers.")

    if raw_text and TABLE_OR_COLUMN_NOISE_RE.search(raw_text):
        score -= 10
        deductions.append("Complex layout or inline table boundaries detected which may confuse basic ATS parsers.")

    score = max(30, min(100, score))
    return {"score": score, "deductions": deductions}


def compute_keyword_density(structured: dict[str, Any], job_match: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    skills = structured.get("skills", [])
    skill_count = len(skills)

    if job_match and "skills_score" in job_match:
        score = int(job_match["skills_score"])
    else:
        if skill_count >= 12:
            score = 92
        elif skill_count >= 8:
            score = 82
        elif skill_count >= 5:
            score = 72
        elif skill_count >= 2:
            score = 58
        else:
            score = 40

    score = max(20, min(100, score))
    return {"score": score, "skill_count": skill_count}


def compute_content_quality(structured: dict[str, Any]) -> dict[str, Any]:
    score = 100
    deductions = []

    missing_sections = structured.get("missing_sections", [])
    incomplete_sections = structured.get("incomplete_sections", [])

    if missing_sections:
        penalty = min(35, len(missing_sections) * 10)
        score -= penalty
        deductions.append(f"Missing core resume sections: {', '.join(missing_sections)}")

    if incomplete_sections:
        penalty = min(25, len(incomplete_sections) * 8)
        score -= penalty
        for item in incomplete_sections:
            deductions.append(f"{item.get('section', 'Section').capitalize()}: {item.get('reason', 'Incomplete details')}")

    projects = structured.get("projects", [])
    if projects and all(not p.get("technologies") for p in projects):
        score -= 8
        deductions.append("Project entries do not explicitly list technical stack or tools used.")

    score = max(25, min(100, score))
    return {"score": score, "deductions": deductions}


def compute_impact_statements(structured: dict[str, Any]) -> dict[str, Any]:
    bullets = []
    for exp in structured.get("experience", []):
        bullets.extend(exp.get("description", []))
    for proj in structured.get("projects", []):
        bullets.extend(proj.get("description", []))

    if not bullets:
        return {"score": 50, "total_bullets": 0, "action_verb_bullets": 0, "metric_bullets": 0}

    action_count = 0
    metric_count = 0

    for bullet in bullets:
        if ACTION_VERBS_RE.search(bullet):
            action_count += 1
        if METRIC_PATTERNS_RE.search(bullet):
            metric_count += 1

    total = len(bullets)
    action_ratio = action_count / total
    metric_ratio = metric_count / total

    raw_score = int((action_ratio * 55) + (metric_ratio * 45))
    score = max(40, min(98, raw_score + 35))

    return {
        "score": score,
        "total_bullets": total,
        "action_verb_bullets": action_count,
        "metric_bullets": metric_count,
    }


def compute_formatting(structured: dict[str, Any]) -> dict[str, Any]:
    score = 95
    deductions = []

    personal = structured.get("personal", {})
    if not personal.get("email") or "@" not in personal.get("email", ""):
        score -= 10
        deductions.append("Email address is missing or improperly formatted.")
    if not personal.get("phone"):
        score -= 5
        deductions.append("Phone number is omitted from contact details.")

    education = structured.get("education", [])
    if education and any(not ed.get("date") for ed in education):
        score -= 5
        deductions.append("Some education entries are missing graduation dates or timelines.")

    score = max(40, min(100, score))
    return {"score": score, "deductions": deductions}


def generate_improvement_suggestions(
    structured: dict[str, Any],
    ats_data: dict[str, Any],
    keyword_data: dict[str, Any],
    content_data: dict[str, Any],
    impact_data: dict[str, Any],
    formatting_data: dict[str, Any],
    job_match: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    suggestions = []

    # 1. Critical / ATS Parser Issues (Red/Pink Alert Card)
    if structured.get("missing_fields"):
        fields_str = ", ".join(structured["missing_fields"])
        suggestions.append({
            "type": "critical",
            "title": "Contact Information Incomplete",
            "description": f"Missing critical fields: {fields_str}. Ensure your name, email, and phone number are clearly visible at the top.",
        })
    elif ats_data["score"] < 75:
        suggestions.append({
            "type": "critical",
            "title": "ATS Parser Issues Detected",
            "description": "Your resume contains layout or structural anomalies that may hinder parsing in standard ATS systems. Format with clear, single-column sections.",
        })

    # 2. Keyword & Target Job Match Issues (Light Pink Card)
    if job_match and job_match.get("missing_skills"):
        missing_skills = job_match["missing_skills"][:4]
        skills_str = ", ".join(missing_skills)
        suggestions.append({
            "type": "critical_light",
            "title": "Missing Critical Keywords",
            "description": f"Missing target role skills: {skills_str}. Consider highlighting these if you possess hands-on experience with them.",
        })
    elif keyword_data["skill_count"] < 5:
        suggestions.append({
            "type": "critical_light",
            "title": "Low Technical Keyword Density",
            "description": "Fewer than 5 canonical technical skills were identified. Explicitly list core frameworks, tools, and languages to pass keyword filters.",
        })

    # 3. Action Verbs (Yellow/Amber Card)
    total_b = impact_data["total_bullets"]
    action_b = impact_data["action_verb_bullets"]
    if total_b > 0 and (action_b / total_b) < 0.6:
        weak_count = total_b - action_b
        suggestions.append({
            "type": "warning",
            "title": f"Weak Action Verbs in {weak_count} Bullet{'' if weak_count == 1 else 's'}",
            "description": "Replace passive phrases like 'worked on' or 'responsible for' with strong action verbs like 'Led', 'Architected', 'Delivered', or 'Engineered'.",
        })

    # 4. Measurable Metrics (Light Yellow Card)
    metric_b = impact_data["metric_bullets"]
    if total_b > 0 and (metric_b / total_b) < 0.4:
        unquantified = total_b - metric_b
        suggestions.append({
            "type": "improvement",
            "title": f"{unquantified} Bullet{'' if unquantified == 1 else 's'} Missing Metrics",
            "description": "Quantify outcomes with percentages, metrics, or scale where accurate (e.g. 'Reduced load time by 35% for 2M+ users').",
        })

    # 5. Positive Strengths (Green & Light Green Cards)
    if structured.get("education") and all(e.get("degree") and e.get("institution") for e in structured["education"]):
        suggestions.append({
            "type": "positive",
            "title": "Education Section Well-Structured",
            "description": "Degrees, institutions, and timelines are clearly articulated and easily parsed.",
        })

    personal = structured.get("personal", {})
    if personal.get("email") and personal.get("phone") and personal.get("name"):
        suggestions.append({
            "type": "positive_light",
            "title": "Contact Information Complete",
            "description": "Name, email, and phone contact information are present and formatted correctly.",
        })

    return suggestions


def analyze_resume_ai(analysis_data: dict[str, Any], job_data: Optional[dict[str, Any]] = None, job_match: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    structured = analysis_data.get("structured", {})

    ats = compute_ats_compatibility(structured)
    kw = compute_keyword_density(structured, job_match=job_match)
    cq = compute_content_quality(structured)
    imp = compute_impact_statements(structured)
    fmt = compute_formatting(structured)

    # Calculate composite overall score (weighted average)
    overall_float = (
        (ats["score"] * 0.25) +
        (kw["score"] * 0.20) +
        (cq["score"] * 0.25) +
        (imp["score"] * 0.15) +
        (fmt["score"] * 0.15)
    )
    overall = int(round(overall_float))
    overall = max(35, min(99, overall))

    if overall >= 85:
        category_label = "Excellent"
        percentile_label = "Top 10% of candidates"
    elif overall >= 75:
        category_label = "Good"
        percentile_label = "Top 35% of candidates"
    elif overall >= 60:
        category_label = "Average"
        percentile_label = "Top 55% of candidates"
    else:
        category_label = "Needs Improvement"
        percentile_label = "Top 80% of candidates"

    suggestions = generate_improvement_suggestions(
        structured, ats, kw, cq, imp, fmt, job_match=job_match
    )

    return {
        "status": "completed",
        "overall_score": overall,
        "category_label": category_label,
        "percentile_label": percentile_label,
        "metrics": {
            "ats_compatibility": ats["score"],
            "keyword_density": kw["score"],
            "content_quality": cq["score"],
            "impact_statements": imp["score"],
            "formatting": fmt["score"],
        },
        "suggestions": suggestions,
        "has_target_job": job_match is not None,
    }
