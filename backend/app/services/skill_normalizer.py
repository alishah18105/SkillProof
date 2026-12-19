"""Deterministic skill alias normalization and job skill-matching engine.

Never delegates numerical match percentage calculation to an LLM.
Optional skills never affect the required-skill match percentage.
"""

import re
from typing import Dict, Iterable, List, Tuple

CANONICAL_CATEGORIES: Tuple[str, ...] = (
    "Programming Languages",
    "Frontend Development",
    "Backend Development",
    "Frameworks & Libraries",
    "Databases",
    "Tools & Technologies",
    "Cloud Technologies",
    "AI & Machine Learning",
    "Soft Skills",
)

# Maps raw lowercase alias -> (canonical normalized_key, canonical display name)
_SKILL_ALIASES: Dict[str, Tuple[str, str]] = {
    "py": ("python", "Python"),
    "python3": ("python", "Python"),
    "python 3": ("python", "Python"),
    "js": ("javascript", "JavaScript"),
    "ecmascript": ("javascript", "JavaScript"),
    "es6": ("javascript", "JavaScript"),
    "ts": ("typescript", "TypeScript"),
    "postgres": ("postgresql", "PostgreSQL"),
    "psql": ("postgresql", "PostgreSQL"),
    "pg": ("postgresql", "PostgreSQL"),
    "postgresql": ("postgresql", "PostgreSQL"),
    "mongo": ("mongodb", "MongoDB"),
    "mongodb": ("mongodb", "MongoDB"),
    "mysql": ("mysql", "MySQL"),
    "mssql": ("sql server", "SQL Server"),
    "sql server": ("sql server", "SQL Server"),
    "sqlite3": ("sqlite", "SQLite"),
    "sqlite": ("sqlite", "SQLite"),
    "reactjs": ("react", "React"),
    "react.js": ("react", "React"),
    "react js": ("react", "React"),
    "react": ("react", "React"),
    "nextjs": ("next.js", "Next.js"),
    "next.js": ("next.js", "Next.js"),
    "next js": ("next.js", "Next.js"),
    "vuejs": ("vue.js", "Vue.js"),
    "vue.js": ("vue.js", "Vue.js"),
    "vue": ("vue.js", "Vue.js"),
    "nodejs": ("node.js", "Node.js"),
    "node.js": ("node.js", "Node.js"),
    "node js": ("node.js", "Node.js"),
    "node": ("node.js", "Node.js"),
    "expressjs": ("express.js", "Express.js"),
    "express.js": ("express.js", "Express.js"),
    "express": ("express.js", "Express.js"),
    "fast api": ("fastapi", "FastAPI"),
    "fastapi": ("fastapi", "FastAPI"),
    "tailwind": ("tailwind css", "Tailwind CSS"),
    "tailwindcss": ("tailwind css", "Tailwind CSS"),
    "tailwind css": ("tailwind css", "Tailwind CSS"),
    "html5": ("html", "HTML"),
    "html": ("html", "HTML"),
    "css3": ("css", "CSS"),
    "css": ("css", "CSS"),
    "rest api": ("rest apis", "REST APIs"),
    "rest apis": ("rest apis", "REST APIs"),
    "restful api": ("rest apis", "REST APIs"),
    "restful apis": ("rest apis", "REST APIs"),
    "cpp": ("c++", "C++"),
    "c++": ("c++", "C++"),
    "csharp": ("c#", "C#"),
    "c#": ("c#", "C#"),
    "k8s": ("kubernetes", "Kubernetes"),
    "kubernetes": ("kubernetes", "Kubernetes"),
    "gcp": ("google cloud", "Google Cloud"),
    "google cloud platform": ("google cloud", "Google Cloud"),
    "google cloud": ("google cloud", "Google Cloud"),
    "amazon web services": ("aws", "AWS"),
    "aws": ("aws", "AWS"),
    "microsoft azure": ("azure", "Azure"),
    "azure": ("azure", "Azure"),
    "sklearn": ("scikit-learn", "scikit-learn"),
    "scikit learn": ("scikit-learn", "scikit-learn"),
    "scikit-learn": ("scikit-learn", "scikit-learn"),
    "tf": ("tensorflow", "TensorFlow"),
    "tensorflow": ("tensorflow", "TensorFlow"),
    "pytorch": ("pytorch", "PyTorch"),
    "ml": ("machine learning", "Machine Learning"),
    "machine learning": ("machine learning", "Machine Learning"),
    "nlp": ("natural language processing", "Natural Language Processing"),
    "natural language processing": ("natural language processing", "Natural Language Processing"),
    "dl": ("deep learning", "Deep Learning"),
    "deep learning": ("deep learning", "Deep Learning"),
    "llm": ("large language models", "Large Language Models"),
    "llms": ("large language models", "Large Language Models"),
    "docker": ("docker", "Docker"),
    "git": ("git", "Git"),
    "github": ("github", "GitHub"),
    "sql": ("sql", "SQL"),
    "python": ("python", "Python"),
    "javascript": ("javascript", "JavaScript"),
    "typescript": ("typescript", "TypeScript"),
    "java": ("java", "Java"),
    "golang": ("go", "Go"),
    "go": ("go", "Go"),
    "redis": ("redis", "Redis"),
    "graphql": ("graphql", "GraphQL"),
    "supabase": ("supabase", "Supabase"),
    "firebase": ("firebase", "Firebase"),
    "pandas": ("pandas", "Pandas"),
    "numpy": ("numpy", "NumPy"),
    "django": ("django", "Django"),
    "flask": ("flask", "Flask"),
}

_CATEGORY_ALIASES: Dict[str, str] = {
    "programming language": "Programming Languages",
    "programming languages": "Programming Languages",
    "language": "Programming Languages",
    "languages": "Programming Languages",
    "frontend": "Frontend Development",
    "frontend development": "Frontend Development",
    "frontend technology": "Frontend Development",
    "frontend technologies": "Frontend Development",
    "backend": "Backend Development",
    "backend development": "Backend Development",
    "backend technology": "Backend Development",
    "backend technologies": "Backend Development",
    "framework": "Frameworks & Libraries",
    "frameworks": "Frameworks & Libraries",
    "library": "Frameworks & Libraries",
    "libraries": "Frameworks & Libraries",
    "frameworks and libraries": "Frameworks & Libraries",
    "frameworks & libraries": "Frameworks & Libraries",
    "database": "Databases",
    "databases": "Databases",
    "tool": "Tools & Technologies",
    "tools": "Tools & Technologies",
    "development tool": "Tools & Technologies",
    "development tools": "Tools & Technologies",
    "tools & technologies": "Tools & Technologies",
    "tools and technologies": "Tools & Technologies",
    "devops": "Tools & Technologies",
    "cloud": "Cloud Technologies",
    "cloud technology": "Cloud Technologies",
    "cloud technologies": "Cloud Technologies",
    "ai": "AI & Machine Learning",
    "ml": "AI & Machine Learning",
    "ai & ml": "AI & Machine Learning",
    "ai and machine learning": "AI & Machine Learning",
    "ai & machine learning": "AI & Machine Learning",
    "machine learning": "AI & Machine Learning",
    "soft skill": "Soft Skills",
    "soft skills": "Soft Skills",
}

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_skill(name: str) -> Tuple[str, str]:
    """Return (canonical_key, canonical_display_name) for any skill string."""
    cleaned = _WHITESPACE_RE.sub(" ", (name or "").strip())
    lower = cleaned.lower()
    if lower in _SKILL_ALIASES:
        return _SKILL_ALIASES[lower]
    return lower, cleaned


def normalize_category(category: str) -> str:
    """Map arbitrary LLM or client category labels onto canonical categories."""
    cleaned = _WHITESPACE_RE.sub(" ", (category or "").strip()).lower()
    if cleaned in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[cleaned]
    for canonical in CANONICAL_CATEGORIES:
        if canonical.lower() == cleaned:
            return canonical
    return "Tools & Technologies"


def deduplicate_skills(names: Iterable[str]) -> List[Tuple[str, str]]:
    """Return unique (canonical_key, display_name) pairs preserving first order."""
    seen = set()
    out: List[Tuple[str, str]] = []
    for raw in names:
        key, display = normalize_skill(raw)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append((key, display))
    return out


def match_student_skills_to_job(
    confirmed_skills: Iterable[str],
    required_skills: Iterable[str],
    optional_skills: Iterable[str] = (),
) -> Dict[str, object]:
    """Deterministically match a student's CONFIRMED skills against job skills.

    Formula:
        match_percentage = round((len(matched_required) / len(unique_required)) * 100)

    Optional skills never affect `match_percentage`.
    Jobs with no required skills return `match_percentage = 0` without dividing by zero.
    """
    confirmed_keys = {normalize_skill(s)[0] for s in confirmed_skills if (s or "").strip()}

    unique_required = deduplicate_skills(required_skills)
    unique_optional = deduplicate_skills(optional_skills)

    matched_required: List[str] = []
    missing_required: List[str] = []
    for key, display in unique_required:
        if key in confirmed_keys:
            matched_required.append(display)
        else:
            missing_required.append(display)

    required_keys = {k for k, _ in unique_required}
    optional_display: List[str] = []
    matched_optional: List[str] = []
    for key, display in unique_optional:
        if key in required_keys:
            continue
        optional_display.append(display)
        if key in confirmed_keys:
            matched_optional.append(display)

    total_required = len(unique_required)
    match_percentage = (
        round((len(matched_required) / total_required) * 100)
        if total_required > 0
        else 0
    )

    return {
        "match_percentage": match_percentage,
        "matched_skills": matched_required,
        "missing_skills": missing_required,
        "optional_skills": optional_display,
        "matched_optional_skills": matched_optional,
        "has_required_skills": total_required > 0,
    }
