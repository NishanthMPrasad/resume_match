# extractors.py
import os
import re
from datetime import datetime

# --- robust SkillNer imports (works across package layouts) ---
try:
    from skillNer.general_params import SKILL_DB
    from skillNer.skill_extractor_class import SkillExtractor
except Exception:
    try:
        from skillNer import SkillExtractor  # type: ignore
        from skillNer.general_params import SKILL_DB  # type: ignore
    except Exception as e:
        raise ImportError(
            "Could not import SkillExtractor from skillNer. "
            "Ensure 'skillNer' is installed (try: skillNer==1.0.3)."
        ) from e

from spacy.matcher import PhraseMatcher
import spacy

nlp = spacy.load("en_core_web_sm")
skill_extractor = SkillExtractor(nlp, SKILL_DB, PhraseMatcher)

def load_text_from_file(path: str) -> str:
    """
    Read text from .pdf, .docx, or .txt. Falls back to best-effort decode.
    """
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".pdf":
            import fitz  # PyMuPDF
            out = []
            with fitz.open(path) as doc:
                for page in doc:
                    out.append(page.get_text())
            return "\n".join(out)

        if ext == ".docx":
            import docx2txt
            return docx2txt.process(path) or ""

        if ext in (".txt", ".md"):
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()

        # fallbacks
        try:
            import docx2txt
            txt = docx2txt.process(path)
            if txt:
                return txt
        except Exception:
            pass
        with open(path, "rb") as f:
            return f.read().decode("utf-8", errors="ignore")

    except Exception:
        try:
            with open(path, "rb") as f:
                return f.read().decode("utf-8", errors="ignore")
        except Exception:
            return ""

# ------------------ File Readers ------------------
def extract_text(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import fitz
        out = []
        with fitz.open(path) as doc:
            for page in doc:
                out.append(page.get_text())
        return "\n".join(out)
    elif ext == ".docx":
        import docx
        doc = docx.Document(path)
        return "\n".join(p.text for p in doc.paragraphs)
    else:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

# ------------------ Skill extraction ------------------
def extract_skills(text: str) -> list[str]:
    doc = nlp(text)
    out = skill_extractor.annotate(doc)
    skills = set()

    for m in out.get("results", {}).get("full_matches", []):
        name = m.get("doc_node_value") or m.get("skill_name")
        if name:
            skills.add(name.strip())

    for m in out.get("results", {}).get("ngram_scored", []):
        name = m.get("doc_node_value") or m.get("skill_name")
        if name:
            skills.add(name.strip())

    dedup = {}
    for s in skills:
        k = s.lower()
        if k not in dedup:
            dedup[k] = s
    return sorted(dedup.values(), key=str.lower)

# ------------------ Experience / Education helpers ------------------
MONTH = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9,
    "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12
}
SEASON = {"spring": 3, "summer": 6, "fall": 9, "autumn": 9, "winter": 12}
DATE_WORD = r"(?:\d{4}|Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|spring|summer|fall|autumn|winter)"

def _to_dt(month_word: str | None, year: int | None) -> datetime | None:
    if not year:
        return None
    m = 1
    if month_word:
        m = MONTH.get(month_word.lower()) or SEASON.get(month_word.lower(), 1)
    try:
        return datetime(year, m, 1)
    except Exception:
        return None

def parse_date_range(line: str) -> tuple[datetime | None, datetime | None]:
    s = re.sub(r"[–—\-to]+", "-", line.strip(), flags=re.I)
    years = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", s)]
    start_year = years[0] if years else None

    m = re.search(
        rf"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|spring|summer|fall|autumn|winter)\s+(19\d{{2}}|20\d{{2}})",
        s, flags=re.I
    )
    start_month = m.group(1) if m else None

    if re.search(r"\b(present|current|now)\b", s, flags=re.I):
        end_year = None
        end_month = None
    else:
        end_year = years[-1] if years else None
        m2 = re.search(
            rf"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|spring|summer|fall|autumn|winter)\s+(19\d{{2}}|20\d{{2}})\D*$",
            s, flags=re.I
        )
        end_month = m2.group(1) if m2 else None

    return _to_dt(start_month, start_year), _to_dt(end_month, end_year)

def find_experience_periods(text: str) -> list[str]:
    lines = [re.sub(r"\s+", " ", L).strip() for L in text.splitlines()]
    res: list[str] = []
    for L in lines:
        if re.search(r"\b(19\d{2}|20\d{2})\b", L) and re.search(
            r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|spring|summer|fall|autumn|winter|present|current|now)\b",
            L, flags=re.I,
        ):
            sdt, edt = parse_date_range(L)
            if sdt or edt:
                res.append(L)
    seen = set()
    out = []
    for r in res:
        k = r.lower()
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out

def find_education_periods(text: str) -> list[str]:
    edu_tokens = r"(university|college|bachelor|master|mba|ph\.?d|school|institute|academy|degree|b\.?tech|b\.?e\.|m\.?s\.|m\.?tech)"
    lines = [re.sub(r"\s+", " ", L).strip() for L in text.splitlines()]
    res: list[str] = []
    for L in lines:
        if re.search(edu_tokens, L, flags=re.I) and re.search(r"\b(19\d{2}|20\d{2})\b", L):
            sdt, edt = parse_date_range(L)
            if sdt or edt:
                res.append(L)
    seen = set()
    out = []
    for r in res:
        k = r.lower()
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out

# ------------------ Public API ------------------
def parse_resume(path: str) -> dict:
    text = extract_text(path)
    return {
        "text": text,
        "skills": extract_skills(text),
        "experience_periods": find_experience_periods(text),
        "education_periods": find_education_periods(text),
    }

def parse_jd(path: str) -> dict:
    text = extract_text(path)
    return {"text": text, "skills": extract_skills(text)}
