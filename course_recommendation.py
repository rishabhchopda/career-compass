"""Course Recommendation Engine for CareerCompass.

Recommends personalized learning courses based on the student's Skill Gap Analysis output.
Consumes existing Skill Gap results (skill_priorities, missing_skills, you_already_excel, current_skills)
without recalculating Skill Gap.

Relevance Score Formula (0-100):
- 70%: Priority / Missing skill gap coverage (weighted by gap magnitude)
- 20%: Focus ratio (proportion of course skills addressing missing/priority skills)
- 10%: Market demand weighting (highest job required_score of taught skills)
- Excel Discount: Courses only teaching skills the student already excels in receive lower priority.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

# Canonical course data catalog repository containing 15 verified free learning resources.
COURSE_CATALOG: list[dict[str, Any]] = [
    {
        "id": "forage-deloitte-data-analytics",
        "title": "Deloitte — Data Analytics Job Simulation",
        "platform": "Forage",
        "type": "Job Simulation",
        "description": "Complete practical data analytics tasks guided by Deloitte team members, including data analysis, data visualization, and business recommendations.",
        "url": "https://www.theforage.com/simulations/deloitte-au/data-analytics-s5zy",
        "duration": "2 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": True,
        "skills": ["Data Analysis", "Data Visualization", "Microsoft Excel"],
    },
    {
        "id": "forage-deloitte-technology",
        "title": "Deloitte — Technology Job Simulation",
        "platform": "Forage",
        "type": "Job Simulation",
        "description": "Experience software engineering and coding in a professional environment by solving tech architecture and development tasks.",
        "url": "https://www.theforage.com/simulations/deloitte-au/technology-fz0w",
        "duration": "2 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Intermediate",
        "price": "Free",
        "currency": "INR",
        "certificate": True,
        "skills": ["Python", "Software Engineering", "REST APIs"],
    },
    {
        "id": "forage-deloitte-cyber",
        "title": "Deloitte — Cyber Job Simulation",
        "platform": "Forage",
        "type": "Job Simulation",
        "description": "Analyze web server logs, investigate security breaches, and identify threat patterns in this practical cybersecurity simulation.",
        "url": "https://www.theforage.com/simulations/deloitte-au/cyber-c1e3",
        "duration": "1 hour",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": True,
        "skills": ["Cybersecurity", "Linux", "Bash"],
    },

    {
        "id": "microsoft-python-data-analysis",
        "title": "Explore and analyze data with Python",
        "platform": "Microsoft Learn",
        "type": "Learning Module",
        "description": "Learn essential data science techniques using Python, NumPy, pandas, and Matplotlib to clean, transform, and visualize dataset insights.",
        "url": "https://learn.microsoft.com/en-us/training/modules/explore-analyze-data-with-python/",
        "duration": "4 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["Python", "NumPy", "pandas", "Data Analysis"],
    },
    {
        "id": "microsoft-transact-sql",
        "title": "Get started querying with Transact-SQL",
        "platform": "Microsoft Learn",
        "type": "Learning Path",
        "description": "Master writing relational queries using Transact-SQL (T-SQL) to SELECT, FILTER, JOIN, and modify data stored in SQL databases.",
        "url": "https://learn.microsoft.com/en-us/training/paths/get-started-querying-with-transact-sql/",
        "duration": "5 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["SQL", "Microsoft SQL Server"],
    },
    {
        "id": "microsoft-azure-relational-data",
        "title": "Azure Data Fundamentals — Explore relational data",
        "platform": "Microsoft Learn",
        "type": "Learning Path",
        "description": "Explore relational data concepts, database structures, and fundamental relational database provisioning on Microsoft Azure.",
        "url": "https://learn.microsoft.com/en-us/training/paths/azure-data-fundamentals-explore-relational-data/",
        "duration": "3 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["SQL", "Azure", "Microsoft SQL Server"],
    },
    {
        "id": "microsoft-data-analytics",
        "title": "Get started with Microsoft data analytics",
        "platform": "Microsoft Learn",
        "type": "Learning Path",
        "description": "Understand the role of a data analyst and build interactive business intelligence reports and dashboards using Power BI.",
        "url": "https://learn.microsoft.com/en-us/training/paths/data-analytics-microsoft/",
        "duration": "4 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["Data Analysis", "Data Visualization", "Power BI"],
    },
    {
        "id": "microsoft-azure-sql",
        "title": "Azure SQL Fundamentals",
        "platform": "Microsoft Learn",
        "type": "Learning Path",
        "description": "Learn fundamental database architecture, query optimization, security, and cloud deployment options with Azure SQL.",
        "url": "https://learn.microsoft.com/en-us/training/paths/azure-sql-fundamentals/",
        "duration": "6 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Intermediate",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["SQL", "Azure", "REST APIs"],
    },
    {
        "id": "aws-cloud-practitioner",
        "title": "AWS Cloud Practitioner Essentials",
        "platform": "AWS",
        "type": "Course",
        "description": "Foundational course introducing AWS cloud concepts, core services (EC2, S3, IAM, VPC), security, pricing, and architecture.",
        "url": "https://aws.amazon.com/training/learn-about/cloud-practitioner/",
        "duration": "6 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["AWS", "Cloud Computing"],
    },
    {
        "id": "aws-builder-labs",
        "title": "AWS Developer Training & Labs",
        "platform": "AWS",
        "type": "Hands-on Lab",
        "description": "Hands-on self-paced training resources to configure AWS cloud services, deploy containers, and build scalable applications.",
        "url": "https://aws.amazon.com/training/learn-about/developer/",
        "duration": "3 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Beginner",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["AWS", "Cloud Computing", "Docker"],
    },
    {
        "id": "aws-data-engineering",
        "title": "Data Engineering on AWS — Ramp-Up Guide",
        "platform": "AWS",
        "type": "Learning Guide",
        "description": "Comprehensive role-based AWS learning guide for building scalable data pipelines, data lakes, and analytics architectures.",
        "url": "https://aws.amazon.com/training/ramp-up-guides/",
        "duration": "4 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Intermediate",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["AWS", "Data Engineering", "SQL", "Data Analysis"],
    },
    {
        "id": "aws-machine-learning",
        "title": "AWS Machine Learning & AI Fundamentals",
        "platform": "AWS",
        "type": "Course",
        "description": "Introduction to machine learning workflows, artificial intelligence concepts, and pre-trained AI services available on AWS.",
        "url": "https://aws.amazon.com/training/learn-about/machine-learning/",
        "duration": "5 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Intermediate",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["AWS", "Machine Learning", "Artificial Intelligence"],
    },
    {
        "id": "microsoft-azure-databricks",
        "title": "Explore Azure Databricks",
        "platform": "Microsoft Learn",
        "type": "Learning Module",
        "description": "Build large-scale data analytics pipelines using Azure Databricks, Apache Spark, PySpark notebooks, and SQL workloads.",
        "url": "https://learn.microsoft.com/en-us/training/modules/explore-azure-databricks/",
        "duration": "6 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Intermediate",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["Azure", "SQL", "Data Engineering", "Data Analysis"],
    },
    {
        "id": "microsoft-advanced-transact-sql",
        "title": "Get started with Transact-SQL programming",
        "platform": "Microsoft Learn",
        "type": "Learning Module",
        "description": "Master advanced SQL query techniques including subqueries, CTEs, stored procedures, and complex data transformations.",
        "url": "https://learn.microsoft.com/en-us/training/modules/get-started-transact-sql-programming/",
        "duration": "3 hours",
        "rating": None,
        "learner_count": None,
        "difficulty": "Advanced",
        "price": "Free",
        "currency": "INR",
        "certificate": False,
        "skills": ["SQL", "Microsoft SQL Server"],
    },
]


def get_all_courses() -> list[dict[str, Any]]:
    """Returns all available course records from the repository."""
    return list(COURSE_CATALOG)


def _normalize_skill_name(name: str) -> str:
    """Helper to normalize skill string for fuzzy matching."""
    if not name:
        return ""
    # Lowercase, replace non-alphanumeric (except + and #) with single space
    clean = re.sub(r"[^\w\+#\.]+", " ", name.strip().lower())
    return clean.strip()


def calculate_course_relevance(
    course: dict[str, Any],
    skill_gap_analysis: dict[str, Any]
) -> int:
    """
    Calculates a 0-100 relevance score for a course given a student's Skill Gap analysis.

    Score Breakdown:
    - 70% Coverage of priority/missing skill gaps
    - 20% Focus ratio (relevance of taught skills)
    - 10% Market demand weighting
    """
    if not skill_gap_analysis or not skill_gap_analysis.get("has_resume"):
        return 0

    course_skills_raw = course.get("skills") or []
    if not course_skills_raw:
        return 0

    course_skills_norm = {_normalize_skill_name(s) for s in course_skills_raw if s}

    # Extract Skill Gap metrics
    priorities = skill_gap_analysis.get("skill_priorities") or []
    missing_skills = skill_gap_analysis.get("missing_skills") or []
    excel_skills = skill_gap_analysis.get("you_already_excel") or []

    # Map priority skills to gap points (positive magnitude) and required scores
    priority_map: dict[str, dict[str, Any]] = {}
    total_gap_pts = 0

    for item in priorities:
        s_name = item.get("skill_name", "")
        norm = _normalize_skill_name(s_name)
        if not norm:
            continue
        gap = abs(item.get("gap_pts", 0))
        req_score = item.get("required_score", 50)
        priority_map[norm] = {
            "display": s_name,
            "gap": gap,
            "required_score": req_score,
        }
        total_gap_pts += gap

    missing_norm = {_normalize_skill_name(s) for s in missing_skills if s}
    excel_norm = {_normalize_skill_name(e.get("skill_name", "")) for e in excel_skills if e.get("skill_name")}

    # Component 1: Priority / Missing Skill Coverage (70%)
    covered_gap_pts = 0
    covered_priority_count = 0
    covered_missing_count = 0
    max_covered_req_score = 0

    for c_skill in course_skills_norm:
        if c_skill in priority_map:
            p_info = priority_map[c_skill]
            covered_gap_pts += p_info["gap"]
            covered_priority_count += 1
            if p_info["required_score"] > max_covered_req_score:
                max_covered_req_score = p_info["required_score"]
        elif c_skill in missing_norm:
            covered_missing_count += 1

    if total_gap_pts > 0:
        coverage_score = (covered_gap_pts / total_gap_pts) * 70.0
    elif missing_norm:
        coverage_score = (covered_missing_count / max(1, len(missing_norm))) * 70.0
    else:
        coverage_score = 0.0

    # Cap coverage component at 70 points max (e.g. if single course covers all gaps)
    coverage_score = min(70.0, coverage_score)

    # Component 2: Focus Ratio (20%)
    # Ratio of course skills that address missing/priority skills vs total skills in course
    relevant_taught_count = covered_priority_count + covered_missing_count
    focus_ratio = relevant_taught_count / max(1, len(course_skills_norm))
    focus_score = focus_ratio * 20.0

    # Component 3: Market Demand Weighting (10%)
    # Highest required_score among matched priority skills
    demand_score = (max_covered_req_score / 100.0) * 10.0

    total_score = coverage_score + focus_score + demand_score

    # Penalty check: If course ONLY covers already-excelled skills and ZERO missing/priority skills
    excelled_taught_count = sum(1 for c_skill in course_skills_norm if c_skill in excel_norm)
    if relevant_taught_count == 0:
        if excelled_taught_count > 0:
            total_score = min(15.0, total_score)
        else:
            total_score = 0.0

    final_score = int(round(total_score))
    return max(0, min(100, final_score))


def recommend_courses_for_student(
    skill_gap_analysis: dict[str, Any] | None,
    catalog: Sequence[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """
    Main entry point for course recommendation logic.

    Consumes skill_gap_analysis dictionary and catalog of courses.
    Returns structured dict with status flags, priority skills list, and sorted recommended courses.
    """
    if catalog is None:
        catalog = get_all_courses()

    if not skill_gap_analysis or not skill_gap_analysis.get("has_resume"):
        return {
            "has_resume": False,
            "has_skill_gap": False,
            "priority_skills": [],
            "courses": [],
        }

    # Extract priority skills display names
    skill_priorities = skill_gap_analysis.get("skill_priorities") or []
    missing_skills = skill_gap_analysis.get("missing_skills") or []
    priority_names = [p["skill_name"] for p in skill_priorities if p.get("skill_name")]

    if not priority_names and missing_skills:
        priority_names = list(missing_skills)

    has_gaps = len(priority_names) > 0 or len(missing_skills) > 0

    if not has_gaps or not skill_gap_analysis.get("has_relevant_jobs"):
        return {
            "has_resume": True,
            "has_skill_gap": False,
            "priority_skills": [],
            "courses": [],
        }

    # Score each course in catalog
    scored_courses = []
    for c in (catalog or []):
        if not c or not isinstance(c, dict):
            continue

        c_copy = dict(c)
        score = calculate_course_relevance(c_copy, skill_gap_analysis)
        c_copy["relevance_score"] = score
        scored_courses.append(c_copy)

    # Sort courses by relevance_score descending, then rating descending, then title ascending
    scored_courses.sort(
        key=lambda item: (
            item.get("relevance_score", 0),
            float(item.get("rating", 0.0) if item.get("rating") is not None else 0.0),
            str(item.get("title", "")).lower()
        ),
        reverse=True
    )

    return {
        "has_resume": True,
        "has_skill_gap": True,
        "priority_skills": priority_names,
        "courses": scored_courses,
    }
