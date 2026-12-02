import html
import json
import os
import random
import re
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlparse

import requests
import urllib3
from bs4 import BeautifulSoup
from dotenv import load_dotenv

try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

try:
    from deep_translator import GoogleTranslator
except ImportError:
    GoogleTranslator = None

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==========================================
# CORE CONSTANTS (PREFERENCE-FREE)
# ==========================================
load_dotenv()

CONFIG_PATH = os.environ.get("JOB_BOT_CONFIG", "config.json")
DB_PATH = os.environ.get("JOB_BOT_DB", "jobs.db")
DHAKA_TZ = timezone(timedelta(hours=6))

AGGREGATOR_COMPANIES = (
    "nextjobz",
    "bdjobs",
    "skill.jobs",
    "dhakacareers",
    "jobxprss",
)

MIRROR_DOMAINS = (
    "dohaj.com",
    "tbsgraduates.net",
    "excellencebangladesh.com",
    "dhakacareers.com",
    "ezjobsbangla.com",
    "skill.jobs",
    "thecvguy.net",
)

CLOSED_PHRASES = (
    "no longer accepting applications",
    "this job is no longer available",
    "this job has expired",
    "application deadline has passed",
    "position has been filled",
    "job is closed",
    "vacancy closed",
    "expired job",
    "deadline over",
    "আবেদনের সময় শেষ",
    "মেয়াদ উত্তীর্ণ",
)

DIRECT_CAREER_PAGES = [
    {
        "company": "Eskayef Pharmaceuticals",
        "url": "https://skfbd.com/career",
        "job_path_hints": ("/career/",),
        "require_bd_text": False,
    },
    {
        "company": "Robi Axiata",
        "url": "https://www.robicareer.com/job-portal",
        "job_path_hints": ("/job", "job-details", "vacancy"),
        "require_bd_text": False,
    },
    {
        "company": "BAT Bangladesh",
        "url": "https://careers.bat.com/en/location/bangladesh-jobs/1045/1210997/2",
        "job_path_hints": ("/en/job/", "/job/"),
        "require_bd_text": True,
    },
    {
        "company": "Pathao",
        "url": "https://careers.pathao.com/blog/jobs/",
        "job_path_hints": ("/blog/jobs/", "/jobs/"),
        "require_bd_text": False,
    },
    {
        "company": "Square Pharmaceuticals",
        "url": "https://www.squarepharma.com.bd/career.php",
        "job_path_hints": ("career", "job"),
        "require_bd_text": False,
    },
    {
        "company": "Renata PLC",
        "url": "https://renata-ltd.com/career/",
        "job_path_hints": ("career", "job"),
        "require_bd_text": False,
    },
]

BANK_DOMAINS = [
    "bracbank.com",
    "bracbank.taleo.net",
    "citybankplc.com",
    "ebl.bdjobs.com",
    "dutchbanglabank.com",
    "primebank.com.bd",
    "mutualtrustbank.com",
    "ucb.com.bd",
    "bankasia-bd.com",
    "dhakabankltd.com",
    "pubalibangla.com",
    "erecruitment.bb.org.bd",
    "jobs.standardchartered.com",
    "mycareer.hsbc.com",
]

GLOBAL_MNC_DOMAINS = [
    "careers.unilever.com",
    "careers.bat.com",
    "careers.chevron.com",
    "careers.dhl.com",
    "jobs.jti.com",
    "uber.com",
    "marico.com",
    "careers.reckitt.com",
    "boards.greenhouse.io",
    "jobs.lever.co",
    "myworkdayjobs.com",
    "jobs.smartrecruiters.com",
]

LOCAL_COMPANY_DOMAINS = [
    "robicareer.com",
    "grameenphone.com",
    "banglalink.net",
    "fa-esth-saasfaprod1.fa.ocs.oraclecloud.com",
    "bkash.com",
    "nagad.com.bd",
    "careers.pathao.com",
    "chaldal.com",
    "shopup.org",
    "careers.brac.net",
    "skfbd.com",
    "squarepharma.com.bd",
    "inceptapharma.com",
    "renata-ltd.com",
    "beximcopharma.com",
    "aci-bd.com",
    "waltonbd.com",
    "mghgroup.com",
    "mgi.org",
    "rancon.com.bd",
    "rancondevelopments.com",
    "nestle.com.bd",
    "bergerbd.com",
    "dohaj.com",
    "tbsgraduates.net",
    "excellencebangladesh.com",
    "dhakacareers.com",
]

FRIENDLY_DOMAIN_NAMES = {
    "bb.org.bd": "Bangladesh Bank",
    "skfbd.com": "Eskayef Pharmaceuticals",
    "robicareer.com": "Robi Axiata",
    "grameenphone.com": "Grameenphone",
    "banglalink.net": "Banglalink",
    "fa-esth-saasfaprod1.fa.ocs.oraclecloud.com": "Banglalink",
    "bkash.com": "bKash",
    "nagad.com.bd": "Nagad",
    "careers.pathao.com": "Pathao",
    "pathao.com": "Pathao",
    "careers.unilever.com": "Unilever Bangladesh",
    "careers.bat.com": "BAT Bangladesh",
    "batbangladesh.com": "BAT Bangladesh",
    "careers.chevron.com": "Chevron Bangladesh",
    "bangladesh.chevron.com": "Chevron Bangladesh",
    "careers.dhl.com": "DHL Bangladesh",
    "jobs.jti.com": "JTI Bangladesh",
    "uber.com": "Uber Bangladesh",
    "marico.com": "Marico Bangladesh",
    "careers.reckitt.com": "Reckitt Bangladesh",
    "nestle.com.bd": "Nestlé Bangladesh",
    "bergerbd.com": "Berger Paints Bangladesh",
    "mghgroup.com": "MGH Group",
    "mgi.org": "Meghna Group (MGI)",
    "rancon.com.bd": "Rancon Holdings",
    "rancondevelopments.com": "Rancon Developments",
    "squarepharma.com.bd": "Square Pharmaceuticals",
    "inceptapharma.com": "Incepta Pharmaceuticals",
    "renata-ltd.com": "Renata PLC",
    "beximcopharma.com": "Beximco Pharmaceuticals",
    "aci-bd.com": "ACI Limited",
    "waltonbd.com": "Walton",
    "jobs.standardchartered.com": "Standard Chartered",
    "mycareer.hsbc.com": "HSBC Bangladesh",
}

KNOWN_EMPLOYERS = (
    "Unilever", "Grameenphone", "Robi", "Banglalink", "Marico", "BAT Bangladesh",
    "British American Tobacco", "Chevron", "DHL", "Pathao", "Uber", "bKash",
    "Nagad", "JTI", "MGH Group", "Meghna Group", "Rancon", "Eskayef",
    "Square Pharmaceuticals", "Incepta", "Renata", "Beximco", "Nestle", "Nestlé",
    "Reckitt", "Berger", "Standard Chartered", "HSBC", "BRAC Bank", "City Bank",
    "Eastern Bank", "Dutch-Bangla Bank", "Prime Bank", "Mutual Trust Bank",
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,bn;q=0.8",
}

BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
BANGLA_MONTHS = {
    "জানুয়ারি": "January", "জানুয়ারি": "January", "জানুয়ারী": "January",
    "ফেব্রুয়ারি": "February", "ফেব্রুয়ারি": "February", "ফেব্রুয়ারী": "February",
    "মার্চ": "March",
    "এপ্রিল": "April",
    "মে": "May",
    "জুন": "June",
    "জুলাই": "July",
    "আগস্ট": "August", "আগষ্ট": "August",
    "সেপ্টেম্বর": "September",
    "অক্টোবর": "October",
    "নভেম্বর": "November",
    "ডিসেম্বর": "December",
}

BASE_BANGLA_GLOSSARY = {
    "নিয়োগ বিজ্ঞপ্তি": "Job Circular",
    "সরকারি চাকরি": "Government Job",
    "বাংলাদেশ ব্যাংক": "Bangladesh Bank",
    "ব্যাংক": "Bank",
    "কর্মকর্তা": "Officer",
    "ঢাকা": "Dhaka",
    "গ্রেড-৯": "Grade-9",
    "গ্রেড-১০": "Grade-10",
    "৯ম গ্রেড": "Grade-9",
    "১০ম গ্রেড": "Grade-10",
}

_TRANSLATION_CACHE: dict[str, str] = {}


def now_dhaka() -> datetime:
    return datetime.now(DHAKA_TZ)


def load_config(path: str) -> dict:
    if not os.path.exists(path):
        print(f"Missing {path}. Copy config.example.json to {path} and customize your preferences.")
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_or_clause(terms: list[str], fallback: str = "Officer") -> str:
    cleaned = [t.strip() for t in terms if t and t.strip()]
    if not cleaned:
        cleaned = [fallback]
    return "(" + " OR ".join(f'"{t}"' for t in cleaned) + ")"


def safe_get(
    url: str,
    timeout: int = 15,
    allow_redirects: bool = True,
    extra_headers: dict | None = None,
) -> requests.Response:
    """Fetches a URL, retrying with verify=False only when a local SSL chain fails."""
    hdrs = {**HEADERS, **(extra_headers or {})}
    try:
        return requests.get(url, headers=hdrs, timeout=timeout, allow_redirects=allow_redirects)
    except requests.exceptions.SSLError:
        return requests.get(url, headers=hdrs, timeout=timeout, allow_redirects=allow_redirects, verify=False)


# ==========================================
# BANGLA DETECTION, TRANSLATION & DATE PARSING
# ==========================================
def contains_bangla(text: str) -> bool:
    return bool(re.search(r"[\u0980-\u09FF]", text or ""))


def normalize_bangla_dates(text: str) -> str:
    out = (text or "").translate(BANGLA_DIGITS)
    for bn_m, en_m in BANGLA_MONTHS.items():
        out = out.replace(bn_m, en_m)
    return out


def translate_bn_to_en(text: str, max_len: int = 1200, extra_glossary: dict | None = None) -> str:
    if not text or not contains_bangla(text):
        return text or ""

    snippet = " ".join(text.split())[:max_len]
    if snippet in _TRANSLATION_CACHE:
        return _TRANSLATION_CACHE[snippet]

    translated = ""
    if GoogleTranslator is not None:
        try:
            translated = GoogleTranslator(source="bn", target="en").translate(snippet) or ""
            time.sleep(0.4)
        except Exception as e:
            print(f"[Translator] Fallback triggered ({e})")

    if not translated:
        glossary = {**BASE_BANGLA_GLOSSARY, **(extra_glossary or {})}
        translated = normalize_bangla_dates(snippet)
        for bn_term, en_term in glossary.items():
            translated = translated.replace(bn_term, en_term)

    _TRANSLATION_CACHE[snippet] = translated
    return translated


# ==========================================
# DATABASE (DEDUPLICATION & DAILY RUN LOG)
# ==========================================
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                dedupe_key TEXT NOT NULL,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                location TEXT,
                category TEXT,
                url TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS run_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT NOT NULL,
                sent_count INTEGER NOT NULL
            )
        """)


def log_daily_run(sent_count: int):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO run_history (run_at, sent_count) VALUES (?, ?)",
            (now_dhaka().isoformat(), sent_count),
        )


def normalize_key(title: str, company: str) -> str:
    clean = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
    return f"{clean(title)}::{clean(company)}"


def is_seen(job_id: str, title: str, company: str) -> bool:
    dkey = normalize_key(title, company)
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT 1 FROM jobs WHERE job_id = ? OR dedupe_key = ?",
            (job_id, dkey),
        ).fetchone()
        return row is not None


def log_job(job: dict, status: str, category: str = "General"):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO jobs
            (job_id, dedupe_key, source, title, company, location, category, url, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job["job_id"],
                normalize_key(job["title"], job["company"]),
                job["source"],
                job["title"],
                job["company"],
                job.get("location", "Dhaka"),
                category,
                job["url"],
                status,
                now_dhaka().isoformat(),
            ),
        )


def get_sent_count_last_days(days: int = 7) -> int:
    cutoff = (now_dhaka() - timedelta(days=days)).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = 'sent' AND created_at >= ?",
            (cutoff,),
        ).fetchone()
        return row[0] if row else 0


# ==========================================
# HELPER FILTERS & ACTIVE-HIRING CHECK
# ==========================================
def is_valid_location(loc: str, allowed_locations: list[str]) -> bool:
    if not loc or not allowed_locations:
        return True
    loc_l = loc.lower()
    return any(a.lower() in loc_l for a in allowed_locations)


def passes_quick_filter(job: dict, config: dict) -> bool:
    title_l = job["title"].lower()
    excluded_words = [w.lower() for w in config.get("excluded_title_words", [])]
    blacklist_companies = {c.lower() for c in config.get("blacklist_companies", [])}
    allowed_locations = config.get("allowed_locations", ["dhaka", "remote", "bangladesh", "ঢাকা"])

    if any(bad in title_l for bad in excluded_words):
        return False
    if job["company"].lower() in blacklist_companies:
        return False
    if not is_valid_location(job.get("location", ""), allowed_locations):
        return False
    return True


def is_aggregator_company(company: str) -> bool:
    comp_l = (company or "").strip().lower()
    return any(agg in comp_l for agg in AGGREGATOR_COMPANIES)


def is_mirror_url(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return any(m in host for m in MIRROR_DOMAINS)


def parse_single_date(raw_date: str):
    cleaned = re.sub(r"[.,]+", " ", normalize_bangla_dates(raw_date)).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    for fmt in (
        "%d %b %Y", "%d %B %Y", "%B %d %Y", "%b %d %Y",
        "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y",
    ):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def extract_all_dates(text: str) -> list:
    norm = normalize_bangla_dates(text)
    raw_matches = re.findall(
        r"\b(?:\d{1,2}[\s/\-]+[a-zA-Z]{3,9},?[\s/\-]+\d{4}"
        r"|[a-zA-Z]{3,9}\s+\d{1,2},?\s+\d{4}"
        r"|\d{4}[-/]\d{2}[-/]\d{2}"
        r"|\d{2}[-/]\d{2}[-/]\d{4})\b",
        norm,
    )
    return [d for raw in raw_matches if (d := parse_single_date(raw))]


def has_past_deadline(text: str) -> bool:
    """Marks expired only when the latest explicit deadline on the page is before today."""
    norm = normalize_bangla_dates(text)
    today = now_dhaka().date()
    found_dates = []

    matches_named = re.findall(
        r"(?:application\s+deadline|deadline|last\s+date(?:\s+of\s+application)?|application\s+end\s+date|open\s+until|শেষ\s+তারিখ|আবেদন\s+শেষ)\s*[:\-]?\s*"
        r"(\d{1,2}[\s.\-]+[a-zA-Z]{3,9},?[\s.\-]+\d{4}|[a-zA-Z]{3,9}\s+\d{1,2},?\s+\d{4})",
        norm,
        re.IGNORECASE,
    )
    for raw_date in matches_named:
        parsed = parse_single_date(raw_date.replace("-", " "))
        if parsed:
            found_dates.append(parsed)

    matches_num = re.findall(
        r"(?:application\s+deadline|deadline|last\s+date|application\s+end\s+date|open\s+until|শেষ\s+তারিখ|আবেদন\s+শেষ)\s*[:\-]?\s*"
        r"(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})",
        norm,
        re.IGNORECASE,
    )
    for raw_date in matches_num:
        parsed = parse_single_date(raw_date)
        if parsed:
            found_dates.append(parsed)

    return bool(found_dates) and max(found_dates) < today


def is_currently_hiring(job: dict) -> bool:
    if job.get("is_closed"):
        return False

    url = job["url"]
    if "facebook.com" in url.lower() or job.get("verified_active"):
        return True

    try:
        resp = safe_get(url, timeout=12, allow_redirects=True)
        if resp.status_code in (404, 410):
            return False

        text_l = resp.text.lower()
        if any(phrase in text_l for phrase in CLOSED_PHRASES):
            return False

        if has_past_deadline(resp.text):
            return False

        return True
    except Exception:
        return True


def extract_nextjobz_url(raw_html: str) -> str | None:
    decoded = unquote(raw_html)
    soup = BeautifulSoup(raw_html, "html.parser")
    apply_code = soup.select_one("code#applyUrl")
    if apply_code:
        url_match = re.search(r"https?://[^\s\"'<>]+", apply_code.get_text())
        if url_match:
            candidate = unquote(url_match.group(0))
            qs = parse_qs(urlparse(candidate).query)
            if "url" in qs:
                candidate = unquote(qs["url"][0])
            if "nextjobz.com.bd" in candidate.lower():
                return candidate.split("?")[0]

    match = re.search(r"https?://(?:www\.)?nextjobz\.com\.bd/(?:job|jobs)/[^\s\"'<>?]+", decoded)
    return match.group(0) if match else None


def guess_company_from_text(text: str) -> str | None:
    text_l = (text or "").lower()
    for emp in KNOWN_EMPLOYERS:
        if emp.lower() in text_l:
            return emp

    patterns = (
        r"(?:Company|Employer|Organization|Ministry|Authority)\s*[:\-]\s*([A-Z][A-Za-z0-9 &.,'()-]{2,50})",
        r"\bat\s+([A-Z][A-Za-z0-9 &.,'-]{2,40}(?:\s+(?:Ltd\.?|Limited|PLC|Bank|Group|Bangladesh|Authority|Commission))?)",
    )
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            candidate = m.group(1).strip(" .,-|")
            if candidate and not is_aggregator_company(candidate) and candidate.lower() not in ("dhaka", "bangladesh", "facebook"):
                return candidate
    return None


def enrich_aggregator_job(job: dict) -> dict:
    if job["source"] != "LinkedIn" or not is_aggregator_company(job["company"]):
        return job

    numeric_id = job["job_id"].replace("li_", "")
    if not numeric_id.isdigit():
        return job

    detail_url = f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{numeric_id}"
    snippets = []

    try:
        resp = safe_get(detail_url, timeout=12)
        if resp.status_code == 200:
            raw_html = resp.text
            if any(p in raw_html.lower() for p in CLOSED_PHRASES) or has_past_deadline(raw_html):
                job["is_closed"] = True
                return job

            soup = BeautifulSoup(raw_html, "html.parser")
            desc_el = soup.select_one("div.show-more-less-html__markup, div.description__text")
            if desc_el:
                snippets.append(" ".join(desc_el.get_text(" ", strip=True).split())[:700])

            nj_url = extract_nextjobz_url(raw_html)
            if nj_url:
                try:
                    nj_resp = safe_get(nj_url, timeout=12, allow_redirects=True)
                    if nj_resp.status_code in (404, 410):
                        job["is_closed"] = True
                        return job

                    if nj_resp.status_code == 200:
                        nj_html = nj_resp.text
                        if any(p in nj_html.lower() for p in CLOSED_PHRASES) or has_past_deadline(nj_html):
                            job["is_closed"] = True
                            return job

                        nj_soup = BeautifulSoup(nj_html, "html.parser")
                        page_title = nj_soup.title.get_text(" ", strip=True) if nj_soup.title else ""

                        title_match = re.search(
                            r"^(.+?)\s+at\s+(.+?)\s*[–—|\-]\s*.*\|\s*nextjobz",
                            page_title,
                            re.IGNORECASE,
                        )
                        if title_match:
                            extracted_role, extracted_comp = title_match.group(1).strip(), title_match.group(2).strip()
                            if extracted_comp and not is_aggregator_company(extracted_comp):
                                job["company"] = extracted_comp
                            if extracted_role:
                                job["title"] = extracted_role

                        nj_text = " ".join(nj_soup.get_text(" ", strip=True).split())
                        snippets.insert(0, f"NextJobz Page: {page_title} | {nj_text[:700]}")
                        job["url"] = nj_url
                        job["source"] = "NextJobz (via LinkedIn)"
                except Exception as e:
                    print(f"[NextJobz Enrich] Could not open {nj_url}: {e}")
    except Exception as e:
        print(f"[LinkedIn Enrich] Could not inspect {job['job_id']}: {e}")

    if snippets:
        job["snippet"] = " || ".join(snippets)[:1100]
        if is_aggregator_company(job["company"]):
            job["company"] = guess_company_from_text(job["snippet"]) or "Confidential (via NextJobz)"

    time.sleep(random.uniform(1.2, 2.2))
    return job


def enrich_and_translate_govt_job(job: dict, config: dict) -> dict:
    if not job.get("is_govt") and not contains_bangla(job["title"]) and not contains_bangla(job.get("snippet", "")):
        return job

    url = job["url"]
    if not url.lower().endswith(".pdf") and not job.get("verified_active"):
        try:
            resp = safe_get(url, timeout=12, allow_redirects=True)
            if resp.status_code in (404, 410):
                job["is_closed"] = True
                return job

            if resp.status_code == 200 and "text/html" in resp.headers.get("Content-Type", "").lower():
                raw_html = resp.text
                if any(p in raw_html.lower() for p in CLOSED_PHRASES) or has_past_deadline(raw_html):
                    job["is_closed"] = True
                    return job

                soup = BeautifulSoup(raw_html, "html.parser")
                for tag in soup(["script", "style", "nav", "footer"]):
                    tag.decompose()
                page_text = " ".join(soup.get_text(" ", strip=True).split())[:900]
                if page_text:
                    job["snippet"] = f"{job.get('snippet', '')} | {page_text}".strip(" |")[:1100]
        except Exception:
            pass

    glossary = config.get("bangla_glossary", {})
    if contains_bangla(job["title"]):
        job["title"] = translate_bn_to_en(job["title"], max_len=250, extra_glossary=glossary)
    if contains_bangla(job["company"]):
        job["company"] = translate_bn_to_en(job["company"], max_len=150, extra_glossary=glossary)
    if contains_bangla(job.get("snippet", "")):
        job["snippet"] = translate_bn_to_en(job["snippet"], max_len=1100, extra_glossary=glossary)

    if has_past_deadline(f"{job['title']} {job.get('snippet', '')}"):
        job["is_closed"] = True

    return job


def domain_to_name(url: str) -> str:
    host = urlparse(url).netloc.lower().replace("www.", "")
    for dom, friendly in FRIENDLY_DOMAIN_NAMES.items():
        if dom in host:
            return friendly
    parts = host.split(".")
    if host.endswith(".bdjobs.com") and len(parts) >= 3:
        return parts[0].upper()
    if host.endswith(".teletalk.com.bd") and len(parts) >= 4:
        return f"{parts[0].upper()} (Teletalk)"
    if host.endswith(".gov.bd") and len(parts) >= 3:
        return f"{parts[0].upper()} (Govt)"
    if "taleo.net" in host:
        return parts[0].title()
    return parts[0].replace("-", " ").title() if parts else "Portal"


def run_ddgs_query(query: str, timelimit: str | None = "w", max_results: int = 8) -> list[dict]:
    try:
        kwargs = {"max_results": max_results}
        if timelimit:
            kwargs["timelimit"] = timelimit
        return DDGS().text(query, **kwargs) or []
    except Exception as e:
        print(f"[WebSearch] Skipped query ({e})")
        return []
    finally:
        time.sleep(random.uniform(2.2, 4.0))


# ==========================================
# SOURCE 0: DIRECT CORPORATE CAREER PAGES
# ==========================================
def scan_direct_career_pages() -> list[dict]:
    jobs = []
    today = now_dhaka().date()
    generic_labels = {
        "apply", "apply now", "view details", "details", "read more",
        "more", "more details", "career", "careers", "home",
        "see more", "job portal", "all jobs", "log in", "create an account",
    }

    for cfg in DIRECT_CAREER_PAGES:
        company = cfg["company"]
        page_url = cfg["url"]
        path_hints = tuple(h.lower() for h in cfg.get("job_path_hints", ()))
        require_bd = cfg.get("require_bd_text", False)

        try:
            resp = safe_get(page_url, timeout=15)
            if resp.status_code != 200:
                print(f"[Direct Careers] {company} HTTP {resp.status_code}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            base_clean = page_url.rstrip("/").lower()
            found_by_url: dict[str, dict] = {}

            for a in soup.find_all("a", href=True):
                href = urljoin(page_url, a["href"]).split("#")[0].strip()
                href_clean = href.rstrip("/").lower()
                if not href_clean.startswith("http") or href_clean == base_clean:
                    continue
                if path_hints and not any(h in href_clean for h in path_hints):
                    continue

                link_text = " ".join(a.get_text(" ", strip=True).split())
                card = a.find_parent(["article", "li", "tr", "div"])
                if card and len(card.get_text(" ", strip=True)) < 40 and card.parent:
                    card = card.parent
                card_text = " ".join(card.get_text(" ", strip=True).split()) if card else link_text

                if require_bd and not any(loc in f"{card_text} {href}".lower() for loc in ("bangladesh", "dhaka", "kushtia", "chattogram", "savar")):
                    continue

                title = ""
                if link_text and link_text.lower() not in generic_labels and len(link_text) > 3:
                    title = link_text
                elif card:
                    heading = card.find(["h1", "h2", "h3", "h4", "h5", "strong"])
                    if heading:
                        h_text = " ".join(heading.get_text(" ", strip=True).split())
                        if h_text.lower() not in generic_labels and len(h_text) > 3:
                            title = h_text
                if not title:
                    slug = urlparse(href).path.rstrip("/").split("/")[-1]
                    title = re.sub(r"[-_]+", " ", re.sub(r"-\d+$", "", slug)).title().strip()

                if not title or title.lower() in generic_labels:
                    continue

                card_dates = extract_all_dates(card_text)
                if card_dates and max(card_dates) < today:
                    continue

                if href not in found_by_url or len(title) > len(found_by_url[href]["title"]):
                    dl_tag = max(card_dates).isoformat() if card_dates else str(today.year)
                    found_by_url[href] = {
                        "job_id": f"dir_{abs(hash(href + dl_tag))}",
                        "source": "Direct Career Page",
                        "title": title[:160],
                        "company": company,
                        "location": "Dhaka, Bangladesh",
                        "snippet": card_text[:600],
                        "url": href,
                    }

            print(f"[Direct Careers] {company}: found {len(found_by_url)} active listing(s)")
            jobs.extend(found_by_url.values())
        except Exception as e:
            print(f"[Direct Careers] Error on {company}: {e}")

    return jobs


# ==========================================
# SOURCE 1: BANGLADESH BANK & BSC PORTAL (DIRECT)
# ==========================================
def scan_bangladesh_bank_direct() -> list[dict]:
    jobs = []
    base_url = "https://erecruitment.bb.org.bd/onlineapp/joblist.php"
    today = now_dhaka().date()

    try:
        resp = safe_get(base_url, timeout=20)
        if resp.status_code != 200:
            print(f"[Bangladesh Bank] Direct scan HTTP {resp.status_code}")
            return jobs

        soup = BeautifulSoup(resp.text, "html.parser")
        for row in soup.select("tr"):
            cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
            if len(cells) < 2:
                continue

            row_text = " | ".join(cells)
            if "post name" in row_text.lower() or "job title" in row_text.lower() or cells[0].lower() == "sl":
                continue

            parsed_dates = extract_all_dates(row_text)
            if parsed_dates and max(parsed_dates) < today:
                continue

            link_el = row.find("a", href=True)
            href = urljoin(base_url, link_el["href"]) if link_el else base_url
            if href.lower().startswith("javascript:"):
                href = base_url

            non_date_cells = [c for c in cells if len(c) > 4 and not re.fullmatch(r"[\d\s/\-.:]+", c)]
            if not non_date_cells:
                continue

            title = non_date_cells[0]
            company = non_date_cells[1] if len(non_date_cells) > 1 and "apply" not in non_date_cells[1].lower() else "Bangladesh Bank / BSC"
            if "bank" not in company.lower():
                company = "Bangladesh Bank / BSC"

            jobs.append({
                "job_id": f"bb_{abs(hash(title + company))}",
                "source": "Bangladesh Bank Portal",
                "title": title,
                "company": company,
                "location": "Dhaka, Bangladesh",
                "snippet": f"Bangladesh Bank e-Recruitment Circular: {row_text}",
                "url": href,
                "is_govt": True,
                "verified_active": True,
            })
    except Exception as e:
        print(f"[Bangladesh Bank] Direct scan error: {e}")

    return jobs


# ==========================================
# SOURCE 2: LINKEDIN (PUBLIC, LAST 24 HOURS)
# ==========================================
def scan_linkedin(config: dict) -> list[dict]:
    jobs = []
    search_location = config.get("search_location", "Dhaka, Bangladesh")
    for kw in config.get("search_keywords", []):
        url = (
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
            f"?keywords={quote_plus(kw)}"
            f"&location={quote_plus(search_location)}"
            f"&f_TPR=r86400&f_JT=F&start=0"
        )
        try:
            resp = safe_get(url, timeout=15)
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            for card in soup.select("li"):
                link_el = card.select_one("a.base-card__full-link")
                title_el = card.select_one("h3.base-search-card__title")
                company_el = card.select_one("h4.base-search-card__subtitle")
                loc_el = card.select_one("span.job-search-card__location")
                if not link_el or not title_el:
                    continue

                raw_url = link_el["href"].split("?")[0]
                job_id = f"li_{raw_url.rstrip('/').split('-')[-1]}"
                jobs.append({
                    "job_id": job_id,
                    "source": "LinkedIn",
                    "title": title_el.get_text(strip=True),
                    "company": company_el.get_text(strip=True) if company_el else "Unknown Company",
                    "location": loc_el.get_text(strip=True) if loc_el else search_location,
                    "snippet": "",
                    "url": raw_url,
                })
        except Exception as e:
            print(f"[LinkedIn] Error on '{kw}': {e}")

        time.sleep(random.uniform(2.0, 4.0))
    return jobs


# ==========================================
# SOURCE 3: BDJOBS (CONFIGURED CATEGORY API + HTML FALLBACK)
# ==========================================
def _ci_get(d: dict, *keys: str, default: str = "") -> str:
    lower_map = {k.lower(): v for k, v in d.items()}
    for k in keys:
        val = lower_map.get(k.lower())
        if val not in (None, ""):
            return str(val).strip()
    return default


def scan_bdjobs(config: dict) -> list[dict]:
    jobs = []
    seen_ids = set()
    today = now_dhaka().date()
    bd_headers = {
        "Referer": "https://jobs.bdjobs.com/",
        "Origin": "https://jobs.bdjobs.com",
        "Accept": "application/json, text/plain, */*",
    }

    fcat_pages = config.get("bdjobs_categories", [["", 2]])
    for fcat, max_pg in fcat_pages:
        for pg in range(1, int(max_pg) + 1):
            cat_param = f"&fcat={fcat}" if fcat else ""
            api_url = (
                "https://gateway.bdjobs.com/recruitment-account-test/api/JobSearch/GetJobSearch"
                f"?isPro=1&rpp=50&pg={pg}{cat_param}"
            )
            try:
                resp = safe_get(api_url, timeout=15, extra_headers=bd_headers)
                if resp.status_code != 200:
                    break
                payload = resp.json()
                items = []
                if isinstance(payload, dict):
                    for key in ("data", "premiumData", "common", "jobs"):
                        val = payload.get(key)
                        if isinstance(val, list):
                            items.extend(val)
                elif isinstance(payload, list):
                    items = payload

                if not items:
                    break

                for item in items:
                    if not isinstance(item, dict):
                        continue
                    jid = _ci_get(item, "jobid", "job_id", "id")
                    title = _ci_get(item, "jobtitle", "title", "job_title")
                    if not jid or not title or jid in seen_ids:
                        continue

                    deadline_raw = _ci_get(item, "deadline", "deadlinedb", "applicationdeadline")
                    if deadline_raw:
                        parsed_dl = parse_single_date(deadline_raw)
                        if parsed_dl and parsed_dl < today:
                            continue

                    seen_ids.add(jid)
                    jobs.append({
                        "job_id": f"bd_{jid}",
                        "source": "Bdjobs",
                        "title": title,
                        "company": _ci_get(item, "companyname", "company", default="Unknown Company"),
                        "location": _ci_get(item, "location", "joblocation", default="Dhaka"),
                        "snippet": f"Deadline: {deadline_raw} | {_ci_get(item, 'edurec', 'education', 'jobcontext')} | {_ci_get(item, 'experience', 'exp')}".strip(" |")[:400],
                        "url": f"https://jobs.bdjobs.com/jobdetails.asp?id={jid}",
                        "verified_active": True,
                    })
            except Exception as e:
                print(f"[Bdjobs API] fcat={fcat or 'all'} pg={pg} skipped ({e})")
                break

            time.sleep(0.35)

    if not jobs:
        for kw in config.get("search_keywords", []):
            url = f"https://jobs.bdjobs.com/jobsearch.asp?txtsearch={quote_plus(kw)}"
            try:
                resp = safe_get(url, timeout=15)
                if resp.status_code != 200:
                    continue

                soup = BeautifulSoup(resp.text, "html.parser")
                for card in soup.select("div.sout-jobs-wrapper, div.norm-jobs-wrapper, div.job-card"):
                    link_el = card.select_one("a[href*='jobdetails']")
                    if not link_el:
                        continue
                    href = urljoin("https://jobs.bdjobs.com/", link_el["href"])
                    id_match = re.search(r"id=(\d+)", href)
                    comp_el = card.select_one("div.comp-name-text, .company-name")
                    loc_el = card.select_one("div.locon-text-d, .location")
                    jobs.append({
                        "job_id": f"bd_{id_match.group(1)}" if id_match else f"bd_{abs(hash(href))}",
                        "source": "Bdjobs",
                        "title": link_el.get_text(" ", strip=True),
                        "company": comp_el.get_text(" ", strip=True) if comp_el else "Unknown Company",
                        "location": loc_el.get_text(" ", strip=True) if loc_el else "Dhaka",
                        "snippet": "",
                        "url": href,
                    })
            except Exception as e:
                print(f"[Bdjobs HTML] Error on '{kw}': {e}")
            time.sleep(random.uniform(1.0, 2.0))

    print(f"[Bdjobs] Collected {len(jobs)} active raw listings")
    return jobs


# ==========================================
# SOURCE 4: CAREERJET BD
# ==========================================
def scan_careerjet(config: dict) -> list[dict]:
    jobs = []
    for kw in config.get("search_keywords", []):
        url = f"https://www.careerjet.com.bd/search/jobs?s={quote_plus(kw)}&l=Dhaka&sort=date"
        try:
            resp = safe_get(url, timeout=15)
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            for card in soup.select("article.job"):
                link_el = card.select_one("h2 a")
                if not link_el:
                    continue
                href = urljoin("https://www.careerjet.com.bd", link_el["href"])
                comp_el = card.select_one("p.company")
                loc_el = card.select_one("ul.location li")
                jobs.append({
                    "job_id": f"cj_{abs(hash(href))}",
                    "source": "Careerjet",
                    "title": link_el.get_text(" ", strip=True),
                    "company": comp_el.get_text(" ", strip=True) if comp_el else "Unknown Company",
                    "location": loc_el.get_text(" ", strip=True) if loc_el else "Dhaka",
                    "snippet": "",
                    "url": href,
                })
        except Exception as e:
            print(f"[Careerjet] Error on '{kw}': {e}")
        time.sleep(random.uniform(1.0, 2.0))
    return jobs


# ==========================================
# SOURCES 5-10: SCOPED PORTAL, MNC, SPOTLIGHT, SOCIAL & GOVT SCANNERS
# ==========================================
def scan_bank_portals(config: dict) -> list[dict]:
    jobs = []
    role_clause = build_or_clause(config.get("portal_role_terms", config.get("search_keywords", [])[:6]))
    for i in range(0, len(BANK_DOMAINS), 3):
        chunk = BANK_DOMAINS[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        loc_clause = ' ("Bangladesh" OR "Dhaka")' if any("standardchartered" in d or "hsbc" in d for d in chunk) else ""
        for r in run_ddgs_query(f"({site_clause}){loc_clause} {role_clause}", timelimit="m", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:250]
            if ("standardchartered" in href.lower() or "hsbc" in href.lower()) and not any(
                w in f"{title} {snippet} {href}".lower() for w in ("bangladesh", "dhaka")
            ):
                continue
            jobs.append({
                "job_id": f"bank_{abs(hash(href))}",
                "source": "Bank Portal",
                "title": title,
                "company": domain_to_name(href),
                "location": "Dhaka, Bangladesh",
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_global_mnc_portals(config: dict) -> list[dict]:
    jobs = []
    role_clause = build_or_clause(config.get("portal_role_terms", config.get("search_keywords", [])[:6]))
    for i in range(0, len(GLOBAL_MNC_DOMAINS), 3):
        chunk = GLOBAL_MNC_DOMAINS[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        for r in run_ddgs_query(f'({site_clause}) ("Bangladesh" OR "Dhaka") {role_clause}', timelimit="m", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:300]
            if not any(w in f"{title} {snippet} {href}".lower() for w in ("bangladesh", "dhaka", "chattogram", "sylhet", "kushtia")):
                continue
            jobs.append({
                "job_id": f"mnc_{abs(hash(href))}",
                "source": "MNC Portal",
                "title": title,
                "company": domain_to_name(href),
                "location": "Dhaka, Bangladesh",
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_local_company_portals(config: dict) -> list[dict]:
    jobs = []
    role_clause = build_or_clause(config.get("portal_role_terms", config.get("search_keywords", [])[:6]))
    for i in range(0, len(LOCAL_COMPANY_DOMAINS), 3):
        chunk = LOCAL_COMPANY_DOMAINS[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        for r in run_ddgs_query(f"({site_clause}) {role_clause}", timelimit="m", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:300]
            company = domain_to_name(href)
            if is_mirror_url(href):
                company = guess_company_from_text(f"{title} {snippet}") or company
            jobs.append({
                "job_id": f"comp_{abs(hash(href))}",
                "source": "Company Portal",
                "title": title,
                "company": company,
                "location": "Dhaka, Bangladesh",
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_big_company_spotlights(config: dict) -> list[dict]:
    jobs = []
    year = now_dhaka().year
    role_clause = build_or_clause(config.get("portal_role_terms", config.get("search_keywords", [])[:6]))
    employer_groups = [
        ("MGH Group", "Meghna Group", "Rancon", "bKash", "Pathao", "Nagad"),
        ("Chevron", "DHL", "JTI", "Uber", "Marico", "Nestle", "Reckitt"),
        ("Unilever", "Grameenphone", "Robi", "Banglalink", "BAT Bangladesh"),
    ]
    for group in employer_groups:
        emp_clause = build_or_clause(list(group))
        query = f'{emp_clause} ("Dhaka" OR "Bangladesh") {role_clause} ("hiring" OR "circular" OR "apply" OR "vacancy") {year}'
        for r in run_ddgs_query(query, timelimit="w", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:300]
            jobs.append({
                "job_id": f"spot_{abs(hash(href))}",
                "source": "Employer Spotlight",
                "title": title,
                "company": guess_company_from_text(f"{title} {snippet}") or domain_to_name(href),
                "location": "Dhaka, Bangladesh",
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_facebook_jobs(config: dict) -> list[dict]:
    jobs = []
    keywords = config.get("search_keywords", [])
    for i in range(0, min(len(keywords), 15), 5):
        kw_clause = build_or_clause(keywords[i : i + 5])
        query = f'site:facebook.com "Dhaka" ("hiring" OR "vacancy" OR "apply" OR "circular") {kw_clause}'
        for r in run_ddgs_query(query, timelimit="w", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:250]
            jobs.append({
                "job_id": f"fb_{abs(hash(href))}",
                "source": "Facebook",
                "title": title,
                "company": guess_company_from_text(f"{title} {snippet}") or "Facebook Post",
                "location": "Dhaka, Bangladesh",
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_govt_jobs(config: dict) -> list[dict]:
    jobs = []
    year = now_dhaka().year
    govt_domains = config.get("govt_domains", ["bpsc.gov.bd", "alljobs.teletalk.com.bd", "teletalk.com.bd"])
    en_clause = build_or_clause(config.get("govt_keywords_en", ["Officer", "Assistant Director"]))
    bn_clause = build_or_clause(config.get("govt_keywords_bn", ["নিয়োগ বিজ্ঞপ্তি", "কর্মকর্তা"]))
    site_clause = " OR ".join(f"site:{d}" for d in govt_domains)

    govt_queries = [
        f'({site_clause}) {en_clause} {year}',
        f'(site:teletalk.com.bd OR site:alljobs.teletalk.com.bd) {en_clause}',
        f'site:gov.bd "নিয়োগ বিজ্ঞপ্তি" {bn_clause} {year}',
        f'(site:biddabari.com OR site:exambd.com OR site:ziggasa.com OR site:bdgovtjob.net) ({en_clause} OR {bn_clause}) {year}',
    ]
    for query in govt_queries:
        for r in run_ddgs_query(query, timelimit="m", max_results=10):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            jobs.append({
                "job_id": f"gov_{abs(hash(href))}",
                "source": "Govt Circular",
                "title": title,
                "company": domain_to_name(href),
                "location": "Dhaka, Bangladesh",
                "snippet": r.get("body", "")[:350],
                "url": href,
                "is_govt": True,
            })
    return jobs


# ==========================================
# PURE-PYTHON CONFIG-DRIVEN SCORING ENGINE
# ==========================================
def filter_jobs_python(jobs: list[dict], config: dict) -> list[dict]:
    non_job_pattern = re.compile(
        r"\b(?:sign in|log in|forgot password|privacy policy|career advice|interview tips|cookie policy|admit card|exam result|viva result|mcq question|question solution|recruitment fraud)\b",
        re.IGNORECASE,
    )

    category_rules: dict[str, list[str]] = config.get("category_rules", {})
    govt_cat = config.get("govt_category_name", "Government Jobs")
    govt_domain_terms = [t.lower() for t in config.get("govt_domain_terms", [])]
    skills = [s.lower() for s in config.get("skills", [])]
    boost_terms = [b.lower() for b in config.get("boost_terms", [])]
    min_score = int(config.get("min_match_score", 3))

    matched = []
    for job in jobs:
        title_l = job["title"].lower()
        text_l = f"{job['title']} {job['company']} {job.get('snippet', '')}".lower()

        if not passes_quick_filter(job, config):
            continue
        if non_job_pattern.search(text_l) or has_past_deadline(text_l):
            continue

        if job.get("is_govt"):
            govt_terms = [t.lower() for t in category_rules.get(govt_cat, [])]
            govt_hits = sum(3 if t in title_l else 1 for t in govt_terms if t in text_l)
            domain_ok = (not govt_domain_terms) or any(t in text_l for t in govt_domain_terms)
            if domain_ok and govt_hits >= 2:
                matched.append({**job, "category": govt_cat})
            continue

        best_cat, best_score = None, 0
        for cat, terms in category_rules.items():
            if cat == govt_cat:
                continue
            score = sum(3 if t.lower() in title_l else 1 for t in terms if t.lower() in text_l)
            if score > best_score:
                best_cat, best_score = cat, score

        skill_hits = sum(1 for s in skills if s in text_l)
        boost_hit = 1 if any(b in text_l for b in boost_terms) else 0

        if best_cat and (best_score + skill_hits + boost_hit) >= min_score:
            matched.append({**job, "category": best_cat})

    return matched


# ==========================================
# TELEGRAM NOTIFIER (AUTO-CHUNKING)
# ==========================================
def send_telegram(message: str):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"

    chunks, current = [], ""
    for line in message.splitlines(keepends=True):
        if len(current) + len(line) > 3800:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)

    for chunk in chunks:
        resp = requests.post(
            endpoint,
            json={
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
        if resp.status_code != 200:
            print(f"[Telegram] Failed: {resp.text}")


def build_digest(matched_jobs: list[dict], digest_title: str) -> str:
    today = now_dhaka().strftime("%d %b %Y")
    if not matched_jobs:
        return f"<b>{html.escape(digest_title)} ({today})</b>\n\nNo new active high-match openings found today."

    grouped: dict[str, list[dict]] = {}
    for j in matched_jobs:
        grouped.setdefault(j.get("category", "Matched Roles"), []).append(j)

    lines = [f"<b>{html.escape(digest_title)} ({today}) — {len(matched_jobs)} Active Matches</b>"]
    for cat, items in grouped.items():
        lines.append(f"\n<b>{html.escape(cat)} ({len(items)})</b>")
        for j in items:
            lines.append(
                f'• <a href="{html.escape(j["url"], quote=True)}">'
                f'{html.escape(j["title"])} — {html.escape(j["company"])}</a> '
                f'<i>({html.escape(j["source"])})</i>'
            )
    return "\n".join(lines)


# ==========================================
# MAIN DAILY RUNNER
# ==========================================
def main():
    init_db()
    config = load_config(CONFIG_PATH)

    print("Running 11-channel ingestion pipeline...")
    raw_jobs = []
    raw_jobs.extend(scan_direct_career_pages())
    raw_jobs.extend(scan_bangladesh_bank_direct())
    raw_jobs.extend(scan_linkedin(config))
    raw_jobs.extend(scan_bdjobs(config))
    raw_jobs.extend(scan_careerjet(config))
    raw_jobs.extend(scan_bank_portals(config))
    raw_jobs.extend(scan_global_mnc_portals(config))
    raw_jobs.extend(scan_local_company_portals(config))
    raw_jobs.extend(scan_big_company_spotlights(config))
    raw_jobs.extend(scan_facebook_jobs(config))
    raw_jobs.extend(scan_govt_jobs(config))

    candidates, seen_now = [], set()
    for job in raw_jobs:
        dkey = normalize_key(job["title"], job["company"])
        if dkey in seen_now or is_seen(job["job_id"], job["title"], job["company"]):
            continue
        seen_now.add(dkey)

        if passes_quick_filter(job, config):
            candidates.append(job)
        else:
            log_job(job, status="filtered_out")

    print(f"Enriching {len(candidates)} new candidates...")
    enriched_candidates = []
    for job in candidates:
        job = enrich_aggregator_job(job)
        job = enrich_and_translate_govt_job(job, config)
        if job.get("is_closed"):
            log_job(job, status="expired")
            continue
        enriched_candidates.append(job)

    py_approved = filter_jobs_python(enriched_candidates, config)
    py_approved_ids = {j["job_id"] for j in py_approved}

    active_approved, final_seen_keys = [], set()
    for job in py_approved:
        real_key = normalize_key(job["title"], job["company"])
        if real_key in final_seen_keys or is_seen(job["job_id"], job["title"], job["company"]):
            continue
        if is_currently_hiring(job):
            final_seen_keys.add(real_key)
            active_approved.append(job)

    active_ids = {j["job_id"] for j in active_approved}
    for job in enriched_candidates:
        if job["job_id"] in active_ids:
            match_obj = next(j for j in active_approved if j["job_id"] == job["job_id"])
            log_job(match_obj, status="sent", category=match_obj["category"])
        elif job["job_id"] in py_approved_ids:
            log_job(job, status="expired")
        else:
            log_job(job, status="rule_rejected")

    digest_title = config.get("digest_title", "Daily Job Digest")
    log_daily_run(len(active_approved))
    send_telegram(build_digest(active_approved, digest_title))
    print(f"Done! Sent {len(active_approved)} active links to Telegram.")

    if now_dhaka().weekday() == 4:
        weekly_total = get_sent_count_last_days(7)
        send_telegram(f"<b>Weekly Rollup:</b> Sent <b>{weekly_total}</b> active job links in the last 7 days.")


if __name__ == "__main__":
    main()
