"""Local, explainable PDF resume parsing for CareerCompass.

The parser uses PyMuPDF plus deterministic rules only. It never sends a PDF or
its text to another service, and callers persist only the structured result.
"""

from __future__ import annotations

import re
from typing import Any

import fitz
from resume_ocr import extract_text_with_ocr, is_ocr_available


PARSER_VERSION = "resume-rules-1.1.1"
SKILL_TAXONOMY_VERSION = "2026.2"

# Canonical IDs are stable storage values. Each alias is matched as a whole
# token, so names such as Java do not match JavaScript and SQL does not match
# MySQL. Ambiguous one-letter/common-word aliases are deliberately omitted.
SKILL_TAXONOMY = {
    # Programming languages
    "python": {"display": "Python", "aliases": ("python",)},
    "java": {"display": "Java", "aliases": ("java",)},
    "javascript": {"display": "JavaScript", "aliases": ("javascript", "java script", "js")},
    "typescript": {"display": "TypeScript", "aliases": ("typescript", "type script", "ts")},
    "php": {"display": "PHP", "aliases": ("php",)},
    "cpp": {"display": "C++", "aliases": ("c++", "cpp", "c plus plus")},
    "csharp": {"display": "C#", "aliases": ("c#", "c sharp", "csharp")},
    "c": {"display": "C", "aliases": ("c language",)},
    "go": {"display": "Go", "aliases": ("golang", "go language")},
    "ruby": {"display": "Ruby", "aliases": ("ruby",)},
    "kotlin": {"display": "Kotlin", "aliases": ("kotlin",)},
    "swift": {"display": "Swift", "aliases": ("swift",)},
    "rust": {"display": "Rust", "aliases": ("rust",)},
    "scala": {"display": "Scala", "aliases": ("scala",)},
    "r": {"display": "R", "aliases": ("r language",)},
    "matlab": {"display": "MATLAB", "aliases": ("matlab",)},
    "bash": {"display": "Bash", "aliases": ("bash", "shell scripting", "shell script")},
    "powershell": {"display": "PowerShell", "aliases": ("powershell",)},
    # Web and APIs
    "html": {"display": "HTML", "aliases": ("html", "html5")},
    "css": {"display": "CSS", "aliases": ("css", "css3")},
    "sass": {"display": "Sass", "aliases": ("sass", "scss")},
    "bootstrap": {"display": "Bootstrap", "aliases": ("bootstrap",)},
    "tailwind_css": {"display": "Tailwind CSS", "aliases": ("tailwind css", "tailwind")},
    "jquery": {"display": "jQuery", "aliases": ("jquery",)},
    "rest_api": {"display": "REST APIs", "aliases": ("rest api", "restful api", "rest apis")},
    "graphql": {"display": "GraphQL", "aliases": ("graphql",)},
    "soap": {"display": "SOAP", "aliases": ("soap api", "soap services")},
    # Frameworks and libraries
    "nodejs": {"display": "Node.js", "aliases": ("node.js", "nodejs", "node js")},
    "react": {"display": "React", "aliases": ("react", "react.js", "reactjs")},
    "angular": {"display": "Angular", "aliases": ("angular", "angularjs", "angular.js")},
    "vuejs": {"display": "Vue.js", "aliases": ("vue.js", "vuejs", "vue js")},
    "nextjs": {"display": "Next.js", "aliases": ("next.js", "nextjs", "next js")},
    "expressjs": {"display": "Express.js", "aliases": ("express.js", "expressjs", "express js")},
    "flask": {"display": "Flask", "aliases": ("flask",)},
    "django": {"display": "Django", "aliases": ("django",)},
    "fastapi": {"display": "FastAPI", "aliases": ("fastapi", "fast api")},
    "spring_boot": {"display": "Spring Boot", "aliases": ("spring boot",)},
    "laravel": {"display": "Laravel", "aliases": ("laravel",)},
    "dotnet": {"display": ".NET", "aliases": (".net", "dotnet", "asp.net")},
    # Databases
    "sql": {"display": "SQL", "aliases": ("sql",)},
    "mysql": {"display": "MySQL", "aliases": ("mysql", "my sql")},
    "postgresql": {"display": "PostgreSQL", "aliases": ("postgresql", "postgres")},
    "sqlite": {"display": "SQLite", "aliases": ("sqlite", "sqlite3")},
    "mongodb": {"display": "MongoDB", "aliases": ("mongodb", "mongo db")},
    "redis": {"display": "Redis", "aliases": ("redis",)},
    "firebase": {"display": "Firebase", "aliases": ("firebase",)},
    "oracle_database": {"display": "Oracle Database", "aliases": ("oracle database", "oracle db")},
    "microsoft_sql_server": {"display": "Microsoft SQL Server", "aliases": ("microsoft sql server", "sql server", "mssql")},
    # Cloud and DevOps
    "aws": {"display": "AWS", "aliases": ("aws", "amazon web services")},
    "azure": {"display": "Azure", "aliases": ("azure", "microsoft azure")},
    "gcp": {"display": "Google Cloud", "aliases": ("google cloud platform", "google cloud", "gcp")},
    "docker": {"display": "Docker", "aliases": ("docker",)},
    "kubernetes": {"display": "Kubernetes", "aliases": ("kubernetes", "k8s")},
    "terraform": {"display": "Terraform", "aliases": ("terraform",)},
    "jenkins": {"display": "Jenkins", "aliases": ("jenkins",)},
    "github_actions": {"display": "GitHub Actions", "aliases": ("github actions",)},
    "ci_cd": {"display": "CI/CD", "aliases": ("ci/cd", "continuous integration", "continuous deployment")},
    "linux": {"display": "Linux", "aliases": ("linux",)},
    "nginx": {"display": "Nginx", "aliases": ("nginx",)},
    # Data and ML
    "machine_learning": {"display": "Machine Learning", "aliases": ("machine learning", "ml/ai", "ai/ml", "ml")},
    "artificial_intelligence": {"display": "Artificial Intelligence", "aliases": ("artificial intelligence",)},
    "data_analysis": {"display": "Data Analysis", "aliases": ("data analysis", "data analytics")},
    "data_visualization": {"display": "Data Visualization", "aliases": ("data visualization", "data visualisation")},
    "pandas": {"display": "pandas", "aliases": ("pandas",)},
    "numpy": {"display": "NumPy", "aliases": ("numpy",)},
    "scikit_learn": {"display": "scikit-learn", "aliases": ("scikit-learn", "scikit learn", "sklearn")},
    "tensorflow": {"display": "TensorFlow", "aliases": ("tensorflow",)},
    "pytorch": {"display": "PyTorch", "aliases": ("pytorch", "py torch")},
    "power_bi": {"display": "Power BI", "aliases": ("power bi",)},
    "tableau": {"display": "Tableau", "aliases": ("tableau",)},
    "excel": {"display": "Microsoft Excel", "aliases": ("microsoft excel", "ms excel", "excel")},
    # Tools
    "git": {"display": "Git", "aliases": ("git",)},
    "github": {"display": "GitHub", "aliases": ("github",)},
    "gitlab": {"display": "GitLab", "aliases": ("gitlab",)},
    "jira": {"display": "Jira", "aliases": ("jira",)},
    "figma": {"display": "Figma", "aliases": ("figma",)},
    "postman": {"display": "Postman", "aliases": ("postman",)},
    "visual_studio_code": {"display": "Visual Studio Code", "aliases": ("visual studio code", "vs code", "vscode")},
    "system_design": {"display": "System Design", "aliases": ("system design", "distributed systems", "system architecture")},
    "cybersecurity": {"display": "Cybersecurity", "aliases": ("cybersecurity", "cyber security", "information security")},
    "data_engineering": {"display": "Data Engineering", "aliases": ("data engineering", "etl pipeline", "data pipelines")},
    "cloud_computing": {"display": "Cloud Computing", "aliases": ("cloud computing", "cloud infrastructure")},
    "software_engineering": {"display": "Software Engineering", "aliases": ("software engineering", "software development")},
}

SECTION_ALIASES = {
    "skills": {"skills", "technical skills", "core skills", "technical competencies", "competencies"},
    "education": {"education", "academic background", "academics", "qualifications"},
    "experience": {"experience", "work experience", "professional experience", "employment", "internships", "internship experience"},
    "projects": {"projects", "personal projects", "academic projects", "project experience"},
    "certifications": {"certifications", "certificates", "licenses and certifications", "courses and certifications"},
}

EMAIL_RE = re.compile(r"(?<![\w.+-])[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![\w.+-])")
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{3,4}(?!\w)")
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
MONTH_PATTERN = r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
DATE_RANGE_RE = re.compile(
    rf"\b(?:(?:{MONTH_PATTERN})\s+)?(?:19|20)\d{{2}}\s*(?:-|\u2013|\u2014|to)\s*"
    rf"(?:Present|Current|(?:(?:{MONTH_PATTERN})\s+)?(?:19|20)\d{{2}})\b",
    re.I,
)
HEADING_RE = re.compile(r"^[A-Za-z][A-Za-z &/,-]{1,60}:?$")
DEGREE_RE = re.compile(r"\b(?:B\.?\s?(?:Tech|E|Sc|A|Com|CA)|M\.?\s?(?:Tech|E|Sc|A|BA|Com|CA)|Bachelor(?:'s)?(?:\s+of\s+(?:Technology|Engineering|Science|Arts|Commerce|Business Administration))?|Master(?:'s)?(?:\s+of\s+(?:Technology|Engineering|Science|Arts|Commerce|Business Administration))?|Associate(?:'s)?|Diploma|Ph\.?D|MBA)\b", re.I)
INSTITUTION_RE = re.compile(r"\b(?:university|college|institute|school|polytechnic|academy)\b", re.I)
ISSUER_RE = re.compile(r"\b(?:aws|amazon|coursera|udemy|microsoft|google|oracle|cisco|ibm|salesforce|linkedin)\b", re.I)
MEASURABLE_RE = re.compile(r"\b\d+(?:[.,]\d+)?(?:%|\+)?\b")
ACTION_RE = re.compile(r"^(?:developed|built|created|designed|implemented|worked|led|managed|improved|deployed|used|responsible|collaborated|contributed)\b", re.I)
UNSUPPORTED_SECTION_HEADINGS = {"summary", "profile", "objective", "achievements", "awards", "languages", "interests", "hobbies", "publications", "references", "activities", "volunteering", "extracurricular activities", "positions of responsibility"}

# ---------------------------------------------------------------------------
# Document-noise filter — PDF/print export artifacts (v1.1.1)
# ---------------------------------------------------------------------------
# Page counter: "1/1", "2/3", "1 / 2", etc. on its own line
_NOISE_PAGE_COUNTER_RE = re.compile(r"^\d+\s*/\s*\d+$")
# Isolated integers that look like page numbers, hours/minutes, or print years (1–9999)
_NOISE_ISOLATED_INT_RE = re.compile(r"^\d{1,4}$")
# PDF print/export timestamp: "05/06/2026, 23", "05/06/2026, 23:45", "05/06/2026"
_NOISE_TIMESTAMP_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}(?:,.*)?$")
# Generated resume filename: "Firstname Lastname_Resume"
_NOISE_RESUME_FILENAME_RE = re.compile(r"^[\w\s.-]+_Resume(?:\.pdf)?$", re.I)
# Broken URL fragment starting with "//" (scheme split across PDF lines)
_NOISE_BROKEN_URL_RE = re.compile(r"^//.*$")
# Known resume-builder path fragments without a full URL
_NOISE_BUILDER_PATH_RE = re.compile(r"^/(?:dashboard|print|export|download|resume|cv)(?:/.*)?$", re.I)
# Bare scheme fragment: "https" or "http" alone on a line
_NOISE_SCHEME_FRAGMENT_RE = re.compile(r"^https?:?$", re.I)
# Resume builder URLs
_NOISE_BUILDER_URL_RE = re.compile(r"^https?://.*(?:tutedude|dashboard/print|resume/print).*$", re.I)

_NOISE_PATTERNS = (
    _NOISE_PAGE_COUNTER_RE,
    _NOISE_ISOLATED_INT_RE,
    _NOISE_TIMESTAMP_RE,
    _NOISE_RESUME_FILENAME_RE,
    _NOISE_BROKEN_URL_RE,
    _NOISE_BUILDER_PATH_RE,
    _NOISE_SCHEME_FRAGMENT_RE,
    _NOISE_BUILDER_URL_RE,
)


def _clean_line(line: str) -> str:
    cleaned = re.sub(r"[\s\xa0]+", " ", line)
    return cleaned.strip(" \t\r\n\u2022|\u2013\u2014")


def _is_noise_line(line: str) -> bool:
    """Return True when *line* matches a known PDF/export artifact pattern."""
    cleaned = _clean_line(line)
    if not cleaned:
        return False
    return any(pattern.fullmatch(cleaned) for pattern in _NOISE_PATTERNS)


def _filter_document_noise(text: str) -> str:
    """Remove obvious PDF/export artifacts from raw extracted text."""
    filtered = []
    for raw_line in text.splitlines():
        if raw_line and _is_noise_line(raw_line):
            continue
        filtered.append(raw_line)
    return "\n".join(filtered)


def _section_for_line(line: str) -> str | None:
    candidate = _clean_line(line).rstrip(":").casefold()
    return next((section for section, aliases in SECTION_ALIASES.items() if candidate in aliases), None)


def _sections_from_text(text: str) -> dict[str, list[str]]:
    sections = {name: [] for name in SECTION_ALIASES}
    current = None
    for raw_line in text.splitlines():
        line = _clean_line(raw_line)
        if not line:
            continue
        section = _section_for_line(line)
        if section:
            current = section
        elif HEADING_RE.fullmatch(line) and line.rstrip(":").casefold() in UNSUPPORTED_SECTION_HEADINGS:
            current = None
        elif current:
            sections[current].append(line)
    return sections


def _name_from_text(text: str) -> str | None:
    for raw_line in text.splitlines()[:12]:
        line = _clean_line(raw_line)
        words = line.split()
        if not line or "@" in line or re.search(r"\d", line) or _section_for_line(line) or not 2 <= len(words) <= 5:
            continue
        if all(re.fullmatch(r"[A-Z][A-Za-z'\u2019-]*\.?", word) for word in words):
            return line
    return None


def _phone_from_text(text: str) -> str | None:
    for match in PHONE_RE.finditer(text):
        value = re.sub(r"\s+", " ", match.group(0)).strip(" .-|")
        if 7 <= len(re.sub(r"\D", "", value)) <= 15:
            return value
    return None


def normalize_skills(text: str) -> tuple[list[str], list[dict[str, str]]]:
    """Find normalized skills in arbitrary resume text without substring matches."""
    matches: list[tuple[int, int, str, str]] = []
    lowered = text.casefold()
    for normalized, details in SKILL_TAXONOMY.items():
        for alias in details["aliases"]:
            match = re.search(r"(?<![a-z0-9])" + re.escape(alias.casefold()) + r"(?![a-z0-9])", lowered)
            if match:
                matches.append((match.start(), match.end(), normalized, text[match.start():match.end()]))
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0]), item[2]))
    skills, corrections, consumed_until = [], [], -1
    for start, end, normalized, detected in matches:
        if start < consumed_until:
            continue
        consumed_until = end
        if normalized not in skills:
            skills.append(normalized)
            corrections.append({"detected": detected, "normalized": normalized, "display": SKILL_TAXONOMY[normalized]["display"]})
    return skills, corrections


def _date_range(value: str) -> str | None:
    match = DATE_RANGE_RE.search(value)
    if match:
        return match.group(0)
    years = YEAR_RE.findall(value)
    return " - ".join(dict.fromkeys(years)) if years else None


def _date_parts(value: str) -> tuple[str | None, str | None]:
    """Split a detected date range without inventing an absent start or end."""
    date_range = _date_range(value)
    if not date_range:
        return None, None
    parts = re.split(r"\s*(?:-|\u2013|\u2014|to)\s*", date_range, maxsplit=1, flags=re.I)
    if len(parts) == 2:
        return parts[0], parts[1]
    return None, date_range


def _split_parts(value: str) -> list[str]:
    return [_clean_line(part) for part in re.split(r"\s*[|]\s*|\s+[-\u2013\u2014]\s+", value) if _clean_line(part)]


def _parse_education(lines: list[str]) -> list[dict[str, Any]]:
    groups: list[list[str]] = []
    for line in lines:
        if DEGREE_RE.search(line) and groups and DEGREE_RE.search(groups[-1][0]):
            groups.append([line])
        elif groups:
            groups[-1].append(line)
        else:
            groups.append([line])
    entries = []
    for group in groups:
        joined = " | ".join(group)
        degree_match = DEGREE_RE.search(joined)
        degree = degree_match.group(0) if degree_match else None
        institution = next((part for line in group for part in _split_parts(line) if INSTITUTION_RE.search(part)), None)
        field_match = re.search(r"\bin\s+([A-Za-z][A-Za-z &/,-]{2,70})(?=(?:\s*[|]|\s*(?:-|\u2013|\u2014)\s*|\b(?:19|20)\d{2}|$))", joined, re.I)
        field = _clean_line(field_match.group(1)) if field_match else None
        start_date, end_date = _date_parts(joined)
        entries.append({"degree": degree, "institution": institution, "dates": _date_range(joined), "start_date": start_date, "end_date": end_date, "field": field})
    return entries


def _looks_experience_header(line: str) -> bool:
    return bool(_date_range(line) and ("|" in line or re.search(r"\b(?:intern|engineer|developer|analyst|designer|manager|associate|consultant|trainee)\b", line, re.I)))


def _dedupe_description_dates(description: list[str], duration: str | None) -> list[str]:
    """Remove description lines that are purely a restatement of the entry duration.

    When the date also appears as an isolated line inside the description list,
    we drop it to prevent showing the same date information twice.
    """
    if not duration:
        return description
    cleaned = []
    for line in description:
        line_date = _date_range(line)
        # Drop only if the *entire* line is the date and it matches duration exactly
        if line_date and line_date == duration and line.strip() == line_date.strip():
            continue
        cleaned.append(line)
    return cleaned


def _classify_experience_group(group: list[str]) -> dict[str, Any]:
    """Classify one experience group into role/organization/duration/description.

    Supports two common layouts:

    Layout 1 — pipe-delimited single header line::

        Software Engineer Intern | Acme Labs | Jun 2024 - Aug 2024
        Built internal tools.

    Layout 2 — multi-line (organisation first, then role, then date)::

        Indus University
        Web Development
        May 2025 - Aug 2025
        Created a website...
    """
    if not group:
        return {"role": None, "organization": None, "duration": None, "description": []}

    header = group[0]
    rest = group[1:]

    # --- Layout 1: classic pipe-delimited or role-keyword in the first line ---
    if "|" in header or re.search(r"\b(?:intern|engineer|developer|analyst|designer|manager|associate|consultant|trainee)\b", header, re.I):
        parts = _split_parts(header)
        duration = _date_range(header)
        non_dates = [part for part in parts if not _date_range(part)]
        role = non_dates[0] if non_dates else None
        organization = non_dates[1] if len(non_dates) > 1 else None
        at_match = re.search(r"^(.*?)\s+at\s+(.+?)(?:\s+[|,-].*)?$", header, re.I)
        if at_match:
            role, organization = _clean_line(at_match.group(1)), _clean_line(at_match.group(2))
        desc = _dedupe_description_dates(rest, duration)
        return {"role": role, "organization": organization, "duration": duration, "description": desc}

    # --- Layout 2: multi-line entry where lines appear one per field ---
    # Walk all lines, collecting non-date lines as header candidates until the
    # first pure-date line; everything after that is description.
    all_lines = [header] + rest
    pre_date: list[str] = []
    duration: str | None = None
    post_date: list[str] = []
    found_date = False
    for line in all_lines:
        if not found_date:
            dr = _date_range(line)
            if dr and line.strip() == dr.strip():
                # Pure date line — marks the split point
                duration = dr
                found_date = True
            elif dr and not ACTION_RE.match(line):
                # Date embedded in a non-action line — treat as date carrier
                duration = dr
                found_date = True
            else:
                pre_date.append(line)
        else:
            post_date.append(line)

    # Identify organization (contains institution keyword) vs role (everything else)
    org_lines = [ln for ln in pre_date if INSTITUTION_RE.search(ln)]
    role_lines = [ln for ln in pre_date if not INSTITUTION_RE.search(ln)]

    organization = org_lines[0] if org_lines else None
    role = role_lines[0] if role_lines else None

    # Positional fallback when no institution keyword was found:
    # First pre-date line = organization (entity), second = role (title/discipline)
    if organization is None and role is None and pre_date:
        organization = pre_date[0]
        role = pre_date[1] if len(pre_date) >= 2 else None
    elif organization is None and role is not None:
        remaining = [ln for ln in pre_date if ln != role]
        organization = remaining[0] if remaining else None

    desc = _dedupe_description_dates(post_date, duration)
    return {"role": role, "organization": organization, "duration": duration, "description": desc}


def _is_company_or_institution(line: str) -> bool:
    return bool(
        INSTITUTION_RE.search(line)
        or re.search(r"\b(?:Inc|Ltd|Corp|LLC|Labs|Technologies|Solutions|Systems|University|College|Institute|School|Company)\b", line, re.I)
    )


def _is_job_title(line: str) -> bool:
    return bool(
        re.search(r"\b(?:intern|engineer|developer|analyst|designer|manager|associate|consultant|trainee|lead|architect|specialist)\b", line, re.I)
    )


def _parse_experience(lines: list[str]) -> list[dict[str, Any]]:
    """Split experience section lines into per-entry groups, then classify each."""
    lines = [ln for ln in lines if not _is_noise_line(ln)]
    if not lines:
        return []

    groups: list[list[str]] = []
    for i, line in enumerate(lines):
        is_classic_header = _looks_experience_header(line) or (" at " in line.casefold())
        
        # Check if line looks like a new entry start:
        # 1. Classic header
        # 2. Or company/title line accompanied by a date in this line or next 1-2 lines
        has_upcoming_date = any(_date_range(lines[j]) for j in range(i, min(i + 3, len(lines))))
        is_entry_start = is_classic_header or (
            (_is_company_or_institution(line) or _is_job_title(line)) and has_upcoming_date
        )

        if not groups:
            groups.append([line])
        elif is_entry_start:
            # Check if current group already has at least one entry header line with a date or title/org
            current_group_has_header = any(_date_range(ln) or _is_company_or_institution(ln) or _is_job_title(ln) for ln in groups[-1])
            if current_group_has_header:
                groups.append([line])
            else:
                groups[-1].append(line)
        else:
            groups[-1].append(line)

    return [_classify_experience_group(g) for g in groups]


def _looks_project_header(line: str) -> bool:
    return bool("|" in line or (_date_range(line) and not ACTION_RE.match(line)) or (":" in line and not ACTION_RE.match(line)))


def _is_pure_date_line(line: str) -> bool:
    cleaned = _clean_line(line)
    if not cleaned:
        return False
    dr = _date_range(cleaned)
    if not dr:
        return False
    # Remove month names, Present/Current, numbers, punctuation, spaces
    without_dates = re.sub(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|Present|Current|\d+)\b",
        "",
        cleaned,
        flags=re.I,
    )
    without_dates = re.sub(r"[,\s/|:\-\u2013\u2014]+", "", without_dates)
    return len(without_dates) == 0


def _parse_projects(lines: list[str]) -> list[dict[str, Any]]:
    lines = [ln for ln in lines if not _is_noise_line(ln)]
    if not lines:
        return []

    groups: list[list[str]] = []
    for line in lines:
        cleaned = _clean_line(line)
        is_date = _is_pure_date_line(line)
        is_heading = cleaned.casefold().rstrip(":") in ("technologies", "technology", "description", "details", "overview") or cleaned.casefold().startswith("technologies:")
        is_action = bool(ACTION_RE.match(cleaned))

        is_new_proj = bool(
            groups
            and not is_date
            and not is_heading
            and not is_action
            and _looks_project_header(line)
        )

        if not groups:
            groups.append([line])
        elif is_new_proj:
            groups.append([line])
        else:
            groups[-1].append(line)

    entries = []
    for group in groups:
        # Collect all date ranges in the group
        date_ranges = []
        for line in group:
            cleaned = _clean_line(line)
            dr = DATE_RANGE_RE.search(cleaned)
            if dr:
                date_ranges.append(dr.group(0))
            else:
                yr = _date_range(cleaned)
                if yr:
                    date_ranges.append(yr)

        # Select best duration (prefer full range over single year)
        duration = None
        range_matches = [d for d in date_ranges if "-" in d or "to" in d or "–" in d or "—" in d]
        if range_matches:
            duration = range_matches[0]
        elif date_ranges:
            duration = date_ranges[0]

        # Extract name: first non-date, non-heading line
        name = None
        for line in group:
            cleaned = _clean_line(line)
            if _is_noise_line(cleaned) or _is_pure_date_line(cleaned):
                continue
            if cleaned.casefold().rstrip(":") in ("technologies", "technology", "description", "details", "overview") or cleaned.casefold().startswith("technologies:"):
                continue
            parts = _split_parts(cleaned)
            name = parts[0] if parts else cleaned
            if ":" in name and not ACTION_RE.match(name):
                name = _clean_line(name.split(":", 1)[0])
            if name:
                break

        # Filter description details
        clean_details = []
        for line in group:
            cleaned = _clean_line(line)
            if not cleaned or _is_noise_line(cleaned) or _is_pure_date_line(cleaned):
                continue
            if name and (cleaned == name or cleaned.startswith(name + " |") or cleaned.startswith(name + ":")):
                continue
            if cleaned.casefold().rstrip(":") in ("technologies", "technology", "description", "details", "overview"):
                continue
            if cleaned.casefold().startswith("technologies:"):
                continue
            clean_details.append(line)

        skill_ids, _ = normalize_skills("\n".join(group))
        entries.append({
            "name": name or None,
            "duration": duration,
            "description": clean_details,
            "technologies": [SKILL_TAXONOMY[skill]["display"] for skill in skill_ids],
        })
    return entries


def _parse_certifications(lines: list[str]) -> list[dict[str, Any]]:
    entries = []
    for line in lines:
        parts = _split_parts(line)
        issuer = next((part for part in parts if re.fullmatch(r"(?:aws|amazon|coursera|udemy|microsoft|google|oracle|cisco|ibm|salesforce|linkedin)", part, re.I)), None)
        if issuer is None:
            issuer = next((part for part in parts if ISSUER_RE.search(part) and part != parts[0]), None)
        issued_by = re.search(r"\b(?:issued|certified)\s+by\s+(.+?)(?:\s*[|,-]\s*|$)", line, re.I)
        if issued_by:
            issuer = _clean_line(issued_by.group(1))
        name = next((part for part in parts if part != issuer and not _date_range(part)), line)
        entries.append({"name": name or None, "issuer": issuer, "date": _date_range(line)})
    return entries


def _incomplete_sections(sections: dict[str, list[str]], structured: dict[str, Any]) -> list[dict[str, str]]:
    incomplete = []
    if sections["skills"] and not structured["skills"]:
        incomplete.append({"section": "skills", "reason": "No skills from the current taxonomy were recognized."})
    if sections["education"] and any(not entry["degree"] or not entry["institution"] for entry in structured["education"]):
        incomplete.append({"section": "education", "reason": "Some education entries are missing a degree or institution."})
    if sections["experience"] and any(not entry["role"] or not entry["organization"] or not entry["duration"] for entry in structured["experience"]):
        incomplete.append({"section": "experience", "reason": "Some experience entries are missing a clear role, organization, or duration."})
    if sections["projects"] and any(not entry["name"] for entry in structured["projects"]):
        incomplete.append({"section": "projects", "reason": "Some project entries are missing a clear project name."})
    elif sections["projects"] and structured["projects"] and all(not entry["technologies"] for entry in structured["projects"]):
        incomplete.append({"section": "projects", "reason": "No project technologies were detected."})
    if sections["certifications"] and any(not entry["name"] for entry in structured["certifications"]):
        incomplete.append({"section": "certifications", "reason": "Some certification entries are missing a name."})
    return incomplete


def _suggestions(structured: dict[str, Any]) -> list[str]:
    suggestions = []
    missing = set(structured["missing_sections"])
    if "certifications" in missing:
        suggestions.append("Add certifications if you have relevant credentials to show.")
    if "projects" in missing:
        suggestions.append("Add projects that demonstrate relevant hands-on work.")
    if "experience" in missing:
        suggestions.append("Add internships, work, volunteering, or other relevant experience if available.")
    if structured["projects"] and all(not entry["technologies"] for entry in structured["projects"]):
        suggestions.append("Name the technologies used in each project where accurate.")
    experience_text = "\n".join("\n".join(entry["description"]) for entry in structured["experience"])
    if structured["experience"] and not MEASURABLE_RE.search(experience_text):
        suggestions.append("Where accurate, quantify experience outcomes with scope, time, or impact.")
    if len(structured["skills"]) < 4:
        suggestions.append("Make relevant technical skills explicit so they can be found reliably.")
    return suggestions[:6]


def analyze_pdf_bytes(pdf_bytes: bytes) -> dict[str, Any]:
    """Analyze a PDF without returning or persisting the raw PDF text."""
    empty_structured = {"personal": {"name": None, "email": None, "phone": None}, "skills": [], "education": [], "experience": [], "projects": [], "certifications": [], "skill_normalizations": [], "missing_fields": ["name", "email", "phone"], "missing_sections": list(SECTION_ALIASES), "incomplete_sections": [], "suggestions": []}
    base = {"parser_version": PARSER_VERSION, "skill_taxonomy_version": SKILL_TAXONOMY_VERSION, "normalized_skills": [], "structured": empty_structured, "extraction_method": "text", "ocr_metadata": None, "error_code": None, "error_message": None}
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except (fitz.FileDataError, RuntimeError, ValueError):
        return {**base, "status": "error", "error_code": "invalid_pdf", "error_message": "The PDF could not be read for analysis."}
    try:
        pages = [document.load_page(index) for index in range(document.page_count)]
        text = "\n".join(page.get_text("text") for page in pages).strip()
        has_images = any(page.get_images(full=True) for page in pages)
    except (fitz.FileDataError, RuntimeError, ValueError):
        return {**base, "status": "error", "error_code": "invalid_pdf", "error_message": "The PDF could not be read for analysis."}
    finally:
        document.close()

    extraction_method = "text"
    ocr_metadata = None

    # Fallback to OCR if normal text extraction yields insufficient text
    if len(text.strip()) < 15:
        ocr_text, ocr_meta = extract_text_with_ocr(pdf_bytes)
        ocr_metadata = ocr_meta
        if ocr_meta.get("success") and len(ocr_text.strip()) >= 15:
            text = ocr_text.strip()
            extraction_method = "ocr"

    if not text:
        status = "scanned" if has_images else "empty"
        if ocr_metadata and not ocr_metadata.get("ocr_available"):
            message = "This appears to be an image-based or scanned PDF. Tesseract OCR is not available on this server. Please upload a text-based PDF."
        else:
            message = "This appears to be an image-based or scanned PDF. OCR could not extract usable text. Please upload a text-based PDF or a clearer scanned resume."
        return {**base, "status": status, "extraction_method": extraction_method, "ocr_metadata": ocr_metadata, "error_code": "no_extractable_text", "error_message": message}

    # Apply document-noise filter before any further parsing so that PDF export
    # artifacts (page counters, timestamps, filename fragments) cannot contaminate
    # extracted sections or skill detection.
    text = _filter_document_noise(text)

    sections = _sections_from_text(text)
    normalized_skills, corrections = normalize_skills(text)
    structured = {
        "personal": {"name": _name_from_text(text), "email": (EMAIL_RE.search(text).group(0) if EMAIL_RE.search(text) else None), "phone": _phone_from_text(text)},
        "skills": [SKILL_TAXONOMY[skill]["display"] for skill in normalized_skills],
        "education": _parse_education(sections["education"]),
        "experience": _parse_experience(sections["experience"]),
        "projects": _parse_projects(sections["projects"]),
        "certifications": _parse_certifications(sections["certifications"]),
        "skill_normalizations": corrections,
        "extraction_method": extraction_method,
        "ocr_metadata": ocr_metadata,
    }
    structured["missing_fields"] = [field for field, value in structured["personal"].items() if not value]
    # Missing means no explicit section/usable entry, even if skills occur in
    # prose elsewhere. This avoids claiming a complete resume from a heading.
    structured["missing_sections"] = [section for section in SECTION_ALIASES if not sections[section] or not structured[section]]
    structured["incomplete_sections"] = _incomplete_sections(sections, structured)
    structured["suggestions"] = _suggestions(structured)
    return {
        "status": "completed",
        "parser_version": PARSER_VERSION,
        "skill_taxonomy_version": SKILL_TAXONOMY_VERSION,
        "normalized_skills": normalized_skills,
        "structured": structured,
        "extraction_method": extraction_method,
        "ocr_metadata": ocr_metadata,
        "error_code": None,
        "error_message": None,
    }


# Category mappings for Skill Taxonomy
SKILL_CATEGORIES = {
    "programming": {"python", "java", "javascript", "typescript", "php", "cpp", "csharp", "c", "go", "ruby", "kotlin", "swift", "rust", "scala", "r", "matlab", "bash", "powershell"},
    "web_frameworks": {"html", "css", "sass", "bootstrap", "tailwind_css", "jquery", "rest_api", "graphql", "soap", "nodejs", "react", "angular", "vuejs", "nextjs", "expressjs", "flask", "django", "fastapi", "spring_boot", "laravel", "dotnet"},
    "databases": {"sql", "mysql", "postgresql", "sqlite", "mongodb", "redis", "firebase", "oracle_database", "microsoft_sql_server"},
    "cloud_devops": {"aws", "azure", "gcp", "docker", "kubernetes", "terraform", "jenkins", "github_actions", "ci_cd", "linux", "nginx"},
    "data_ml": {"machine_learning", "artificial_intelligence", "data_analysis", "data_visualization", "pandas", "numpy", "scikit_learn", "tensorflow", "pytorch", "power_bi", "tableau", "excel"},
    "tools": {"git", "github", "gitlab", "jira", "figma", "postman", "visual_studio_code"},
}


def calculate_resume_skill_score(resume_analysis: dict[str, Any] | None) -> dict[str, Any]:
    """
    Calculates a 0-100 technical Skill Score based exclusively on the active resume analysis.
    
    Formula components:
      1. Skill Breadth (0-50 pts): 8 pts per unique recognized canonical skill (capped at 50)
      2. Category Diversity (0-30 pts): 6 pts per distinct technical category (capped at 30)
      3. Evidence Depth (0-20 pts): 4 pts per multi-section skill evidence (capped at 20)
    
    Returns:
        {
            "available": bool,
            "score": int | None,
            "skills": list[str],
            "skill_count": int,
            "categories": dict[str, list[str]],
            "message": str
        }
    """
    if not resume_analysis or not isinstance(resume_analysis, dict):
        return {
            "available": False,
            "score": None,
            "skills": [],
            "skill_count": 0,
            "categories": {},
            "message": "Upload a resume to calculate",
        }

    status = resume_analysis.get("status")
    if status != "completed":
        return {
            "available": False,
            "score": None,
            "skills": [],
            "skill_count": 0,
            "categories": {},
            "message": "Resume analysis unavailable",
        }

    structured = resume_analysis.get("structured") or resume_analysis.get("extracted_data") or {}

    # Extract all text blocks across different resume sections to evaluate section-level evidence
    section_texts: dict[str, str] = {
        "skills": " ".join(structured.get("skills") or []) if isinstance(structured.get("skills"), list) else str(structured.get("skills") or ""),
        "summary": " ".join(structured.get("summary") or []) if isinstance(structured.get("summary"), list) else str(structured.get("summary") or ""),
        "experience": "",
        "projects": "",
        "education": "",
        "certifications": "",
    }

    # Experience section text
    exp_list = structured.get("experience") or []
    if isinstance(exp_list, list):
        exp_parts = []
        for exp in exp_list:
            if isinstance(exp, dict):
                exp_parts.append(str(exp.get("role") or ""))
                exp_parts.append(str(exp.get("organization") or ""))
                descs = exp.get("description") or []
                if isinstance(descs, list):
                    exp_parts.extend([str(d) for d in descs])
                else:
                    exp_parts.append(str(descs))
        section_texts["experience"] = " ".join(exp_parts)

    # Projects section text
    proj_list = structured.get("projects") or []
    if isinstance(proj_list, list):
        proj_parts = []
        for proj in proj_list:
            if isinstance(proj, dict):
                proj_parts.append(str(proj.get("name") or ""))
                techs = proj.get("technologies") or []
                if isinstance(techs, list):
                    proj_parts.extend([str(t) for t in techs])
                else:
                    proj_parts.append(str(techs))
                descs = proj.get("description") or []
                if isinstance(descs, list):
                    proj_parts.extend([str(d) for d in descs])
                else:
                    proj_parts.append(str(descs))
        section_texts["projects"] = " ".join(proj_parts)

    # Education section text
    edu_list = structured.get("education") or []
    if isinstance(edu_list, list):
        edu_parts = []
        for edu in edu_list:
            if isinstance(edu, dict):
                edu_parts.append(str(edu.get("degree") or ""))
                edu_parts.append(str(edu.get("institution") or ""))
        section_texts["education"] = " ".join(edu_parts)

    # Certifications section text
    cert_list = structured.get("certifications") or []
    if isinstance(cert_list, list):
        cert_parts = []
        for cert in cert_list:
            if isinstance(cert, dict):
                cert_parts.append(str(cert.get("name") or ""))
                cert_parts.append(str(cert.get("issuer") or ""))
        section_texts["certifications"] = " ".join(cert_parts)

    # Normalize skills across each section using canonical taxonomy
    section_skills: dict[str, set[str]] = {}
    all_detected_canonical: set[str] = set()

    for sec_name, sec_text in section_texts.items():
        if sec_text.strip():
            found, _ = normalize_skills(sec_text)
            section_skills[sec_name] = set(found)
            all_detected_canonical.update(found)

    # Also include skills directly listed in structured["skills"] or normalized_skills
    direct_skills = structured.get("skills") or []
    if isinstance(direct_skills, list):
        for sk in direct_skills:
            if isinstance(sk, str):
                found, _ = normalize_skills(sk)
                all_detected_canonical.update(found)

    norm_skills_list = resume_analysis.get("normalized_skills") or []
    if isinstance(norm_skills_list, list):
        all_detected_canonical.update(norm_skills_list)

    if not all_detected_canonical:
        return {
            "available": True,
            "score": 0,
            "skills": [],
            "skill_count": 0,
            "categories": {},
            "message": "No technical skills detected",
        }

    # Format display skills list using canonical taxonomy display names
    display_skills = []
    for can_id in sorted(all_detected_canonical):
        if can_id in SKILL_TAXONOMY:
            display_skills.append(SKILL_TAXONOMY[can_id]["display"])
        else:
            display_skills.append(can_id.capitalize())

    # 1. Skill Breadth (0-50 pts)
    breadth_score = min(50.0, len(all_detected_canonical) * 8.0)

    # 2. Category Diversity (0-30 pts)
    detected_categories: dict[str, list[str]] = {}
    for can_id in all_detected_canonical:
        for cat_name, cat_skills in SKILL_CATEGORIES.items():
            if can_id in cat_skills:
                if cat_name not in detected_categories:
                    detected_categories[cat_name] = []
                disp_name = SKILL_TAXONOMY[can_id]["display"] if can_id in SKILL_TAXONOMY else can_id
                detected_categories[cat_name].append(disp_name)

    category_score = min(30.0, len(detected_categories) * 6.0)

    # 3. Evidence Depth (0-20 pts)
    multi_section_count = 0
    for can_id in all_detected_canonical:
        sections_with_skill = sum(1 for sec, sks in section_skills.items() if can_id in sks)
        if sections_with_skill > 1:
            multi_section_count += 1

    depth_score = min(20.0, multi_section_count * 4.0)

    raw_total = breadth_score + category_score + depth_score
    final_score = max(25, min(100, round(raw_total))) if all_detected_canonical else 0

    return {
        "available": True,
        "score": final_score,
        "skills": display_skills,
        "skill_count": len(display_skills),
        "categories": detected_categories,
        "message": f"{len(display_skills)} skill{'s' if len(display_skills) != 1 else ''} detected in resume",
    }
