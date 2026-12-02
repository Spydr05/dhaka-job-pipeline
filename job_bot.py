import html
import json
import os
import random
import re
import sqlite3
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
# CONFIGURATION
# ==========================================
load_dotenv()

PROFILE_PATH = "profile.json"
DB_PATH = "jobs.db"
DHAKA_TZ = timezone(timedelta(hours=6))

SEARCH_KEYWORDS = [
    "Finance",
    "Accounting",
    "Executive Finance",
    "Accounts Executive",
    "Junior Accountant",
    "Finance Officer",
    "Senior Officer",
    "Senior Officer Finance",
    "Assistant Director",
    "Finance Manager",
    "Accounts Manager",
    "Management Trainee Officer",
    "Probationary Officer",
    "Trainee Assistant Officer",
    "Business Development Executive",
    "Finance Analyst",
    "Business Analyst",
    "Territory Officer",
    "Relationship Officer",
    "AI",
]

# Seniority/leadership titles (senior, sr., manager, agm, dgm, director,
# head of, vp, vice president, lead) are intentionally ALLOWED.
EXCLUDED_TITLE_WORDS = [
    "intern", "internship", "part-time", "part time", "freelance",
    "driver", "peon", "security", "cleaner", "guard", "cook",
    "gardener", "sweeper", "mlss", "office support", "office sohayok",
    "office sahayak", "constable", "sainik", "staff nurse",
    "medical officer", "physician", "pharmacist", "civil engineer",
    "electrical engineer", "mechanical engineer", "sub-assistant engineer",
    "assistant engineer", "lecturer",
    "অফিস সহায়ক", "নিরাপত্তা প্রহরী", "গাড়িচালক", "পরিচ্ছন্নতাকর্মী",
]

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

CLOSED_PHRASES = [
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
]

BLACKLIST_COMPANIES = set()  # e.g. {"Spam Co"}

# Direct company career pages scraped straight from HTML (no search-engine lag)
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
        "require_bd_text": True,  # Ignore global sidebar suggestions (US/Jordan/etc.)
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

# Global MNC & ATS domains — ALWAYS paired with ("Bangladesh" OR "Dhaka")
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

# Local BD corporations, telecoms, MFS, conglomerates, pharma & static BD job mirrors
LOCAL_COMPANY_DOMAINS = [
    # Telecom, MFS & Tech
    "robicareer.com",
    "grameenphone.com",
    "banglalink.net",
    "fa-esth-saasfaprod1.fa.ocs.oraclecloud.com",  # Banglalink Oracle HCM Portal
    "bkash.com",
    "nagad.com.bd",
    "careers.pathao.com",
    "chaldal.com",
    "shopup.org",
    "careers.brac.net",
    # Conglomerates, Pharma & Local MNC Sites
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
    # Static-HTML BD Job Mirrors (transcribe bKash, MGH, MGI, Rancon, Uber, Eskayef)
    "dohaj.com",
    "tbsgraduates.net",
    "excellencebangladesh.com",
    "dhakacareers.com",
]

# Explicit domain-to-display-name mapping for clean Telegram formatting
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

BANGLA_FALLBACK_GLOSSARY = {
    "নিয়োগ বিজ্ঞপ্তি": "Job Circular",
    "বাংলাদেশ ব্যাংক": "Bangladesh Bank",
    "সমন্বিত ব্যাংক": "Combined Bank",
    "ব্যাংকার্স সিলেকশন কমিটি": "Bankers Selection Committee",
    "সহকারী পরিচালক": "Assistant Director",
    "উপ-পরিচালক": "Deputy Director",
    "পরিচালক": "Director",
    "সিনিয়র অফিসার": "Senior Officer",
    "অফিসার (জেনারেল)": "Officer (General)",
    "অফিসার (ক্যাশ)": "Officer (Cash)",
    "হিসাবরক্ষণ কর্মকর্তা": "Accounts Officer",
    "হিসাব রক্ষণ কর্মকর্তা": "Accounts Officer",
    "হিসাবরক্ষক": "Accountant",
    "হিসাব রক্ষক": "Accountant",
    "হিসাব সহকারী": "Accounts Assistant",
    "অর্থ কর্মকর্তা": "Finance Officer",
    "কর পরিদর্শক": "Tax Inspector",
    "নিরীক্ষক": "Auditor",
    "জুনিয়র অডিটর": "Junior Auditor",
    "অডিটর": "Auditor",
    "কর্মকর্তা": "Officer",
    "ব্যাংক": "Bank",
    "সরকারি চাকরি": "Government Job",
    "ঢাকা": "Dhaka",
    "গ্রেড-৯": "Grade-9",
    "গ্রেড-১০": "Grade-10",
    "৯ম গ্রেড": "Grade-9",
    "নবম গ্রেড": "Grade-9",
    "১০ম গ্রেড": "Grade-10",
    "দশম গ্রেড": "Grade-10",
    "অফিস সহায়ক": "Office Support Staff",
    "নিরাপত্তা প্রহরী": "Security Guard",
    "গাড়িচালক": "Driver",
}

_TRANSLATION_CACHE: dict[str, str] = {}


def now_dhaka() -> datetime:
    return datetime.now(DHAKA_TZ)


def safe_get(
    url: str,
    timeout: int = 15,
    allow_redirects: bool = True,
    extra_headers: dict | None = None,
) -> requests.Response:
    """Fetches a URL, retrying with verify=False only if a local SSL chain fails."""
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


def translate_bn_to_en(text: str, max_len: int = 1200) -> str:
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
            print(f"[Translator] GoogleTranslator fallback triggered ({e})")

    if not translated:
        translated = normalize_bangla_dates(snippet)
        for bn_term, en_term in BANGLA_FALLBACK_GLOSSARY.items():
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
def is_valid_location(loc: str) -> bool:
    if not loc:
        return True
    loc_l = loc.lower()
    allowed = [
        "dhaka", "remote", "anywhere in bangladesh", "bangladesh",
        "work from home", "operational headquarters", "head office", "ঢাকা",
    ]
    return any(a in loc_l for a in allowed)


def passes_quick_filter(job: dict) -> bool:
    title_l = job["title"].lower()
    if any(bad in title_l for bad in EXCLUDED_TITLE_WORDS):
        return False
    if job["company"] in BLACKLIST_COMPANIES:
        return False
    if not is_valid_location(job.get("location", "")):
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
    dates = []
    for raw in raw_matches:
        d = parse_single_date(raw)
        if d:
            dates.append(d)
    return dates


def has_past_deadline(text: str) -> bool:
    """Marks expired ONLY if the latest explicit deadline on the page is before today."""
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
        raw_apply = apply_code.get_text()
        url_match = re.search(r"https?://[^\s\"'<>]+", raw_apply)
        if url_match:
            candidate = unquote(url_match.group(0))
            parsed = urlparse(candidate)
            qs = parse_qs(parsed.query)
            if "url" in qs:
                candidate = unquote(qs["url"][0])
            if "nextjobz.com.bd" in candidate.lower():
                return candidate.split("?")[0]

    match = re.search(r"https?://(?:www\.)?nextjobz\.com\.bd/(?:job|jobs)/[^\s\"'<>?]+", decoded)
    return match.group(0) if match else None


def guess_company_from_text(text: str) -> str | None:
    # Fast check for well-known target employers mentioned in mirror/Facebook posts
    known_employers = [
        "Unilever", "Grameenphone", "Robi", "Banglalink", "Marico", "BAT Bangladesh",
        "British American Tobacco", "Chevron", "DHL", "Pathao", "Uber", "bKash",
        "Nagad", "JTI", "MGH Group", "Meghna Group", "Rancon", "Eskayef",
        "Square Pharmaceuticals", "Incepta", "Renata", "Beximco", "Nestle", "Nestlé",
        "Reckitt", "Berger", "Standard Chartered", "HSBC", "BRAC Bank", "City Bank",
        "Eastern Bank", "Dutch-Bangla Bank", "Prime Bank", "Mutual Trust Bank",
    ]
    text_l = (text or "").lower()
    for emp in known_employers:
        if emp.lower() in text_l:
            return emp

    patterns = [
        r"(?:Company|Employer|Organization|Ministry|Authority)\s*[:\-]\s*([A-Z][A-Za-z0-9 &.,'()-]{2,50})",
        r"\bat\s+([A-Z][A-Za-z0-9 &.,'-]{2,40}(?:\s+(?:Ltd\.?|Limited|PLC|Bank|Group|Bangladesh|Authority|Commission))?)",
    ]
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
            if any(phrase in raw_html.lower() for phrase in CLOSED_PHRASES) or has_past_deadline(raw_html):
                job["is_closed"] = True
                return job

            soup = BeautifulSoup(raw_html, "html.parser")
            desc_el = soup.select_one("div.show-more-less-html__markup, div.description__text")
            if desc_el:
                desc_text = " ".join(desc_el.get_text(" ", strip=True).split())
                snippets.append(desc_text[:700])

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
                            extracted_role = title_match.group(1).strip()
                            extracted_comp = title_match.group(2).strip()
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
            guessed = guess_company_from_text(job["snippet"])
            job["company"] = guessed if guessed else "Confidential (via NextJobz)"

    time.sleep(random.uniform(1.2, 2.2))
    return job


def enrich_and_translate_govt_job(job: dict) -> dict:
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

    if contains_bangla(job["title"]):
        job["title"] = translate_bn_to_en(job["title"], max_len=250)
    if contains_bangla(job["company"]):
        job["company"] = translate_bn_to_en(job["company"], max_len=150)
    if contains_bangla(job.get("snippet", "")):
        job["snippet"] = translate_bn_to_en(job["snippet"], max_len=1100)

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
        results = DDGS().text(query, **kwargs)
        return results or []
    except Exception as e:
        print(f"[WebSearch] Skipped query ({e})")
        return []
    finally:
        time.sleep(random.uniform(2.2, 4.0))


# ==========================================
# SOURCE 0: DIRECT CORPORATE CAREER PAGES (ESKAYEF, ROBI, BAT, PATHAO, SQUARE, RENATA)
# ==========================================
def scan_direct_career_pages() -> list[dict]:
    """
    Scrapes static HTML corporate career boards card-by-card so reused URLs
    and newly posted vacancies are caught immediately without waiting on search engines.
    """
    jobs = []
    today = now_dhaka().date()
    generic_link_labels = {
        "apply", "apply now", "view details", "details", "read more",
        "more", "more details", "career", "careers", "home", "life at eskayef",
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

                # For global sites like BAT, skip sidebar jobs from other countries
                if require_bd and not any(loc in f"{card_text} {href}".lower() for loc in ("bangladesh", "dhaka", "kushtia", "chattogram", "savar")):
                    continue

                title = ""
                if link_text and link_text.lower() not in generic_link_labels and len(link_text) > 3:
                    title = link_text
                elif card:
                    heading = card.find(["h1", "h2", "h3", "h4", "h5", "strong"])
                    if heading:
                        h_text = " ".join(heading.get_text(" ", strip=True).split())
                        if h_text.lower() not in generic_link_labels and len(h_text) > 3:
                            title = h_text
                if not title:
                    slug = urlparse(href).path.rstrip("/").split("/")[-1]
                    title = re.sub(r"[-_]+", " ", re.sub(r"-\d+$", "", slug)).title().strip()

                if not title or title.lower() in generic_link_labels:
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
# SOURCE 1: BANGLADESH BANK & COMBINED BANK PORTAL (DIRECT)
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
            if "bangladesh bank" not in company.lower() and "bank" not in company.lower():
                company = "Bangladesh Bank / BSC"

            jobs.append({
                "job_id": f"bb_{abs(hash(title + company))}",
                "source": "Bangladesh Bank Portal",
                "title": title,
                "company": company,
                "location": "Dhaka, Bangladesh",
                "snippet": f"Bangladesh Bank e-Recruitment Official Circular: {row_text}",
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
def scan_linkedin(keywords: list[str]) -> list[dict]:
    jobs = []
    for kw in keywords:
        url = (
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
            f"?keywords={quote_plus(kw)}"
            f"&location={quote_plus('Dhaka, Bangladesh')}"
            f"&f_TPR=r86400"
            f"&f_JT=F"
            f"&start=0"
        )
        try:
            resp = safe_get(url, timeout=15)
            if resp.status_code != 200:
                print(f"[LinkedIn] Skipped '{kw}' (HTTP {resp.status_code})")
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
                    "location": loc_el.get_text(strip=True) if loc_el else "Dhaka",
                    "snippet": "",
                    "url": raw_url,
                })
        except Exception as e:
            print(f"[LinkedIn] Error on '{kw}': {e}")

        time.sleep(random.uniform(2.0, 4.0))
    return jobs


# ==========================================
# SOURCE 3: BDJOBS (CATEGORY-TARGETED API + HTML FALLBACK)
# ==========================================
def _ci_get(d: dict, *keys: str, default: str = "") -> str:
    lower_map = {k.lower(): v for k, v in d.items()}
    for k in keys:
        val = lower_map.get(k.lower())
        if val not in (None, ""):
            return str(val).strip()
    return default


def scan_bdjobs(keywords: list[str]) -> list[dict]:
    jobs = []
    seen_ids = set()
    today = now_dhaka().date()
    bd_headers = {
        "Referer": "https://jobs.bdjobs.com/",
        "Origin": "https://jobs.bdjobs.com",
        "Accept": "application/json, text/plain, */*",
    }

    # Category IDs: 1=Accounting/Finance, 2=Bank/Non-Bank Fin., 8=IT/AI, 9=Marketing/Sales/BD, ""=Latest All
    fcat_pages = [
        ("1", 3),
        ("2", 2),
        ("8", 2),
        ("9", 2),
        ("", 2),
    ]

    for fcat, max_pg in fcat_pages:
        for pg in range(1, max_pg + 1):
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
                    company = _ci_get(item, "companyname", "company", default="Unknown Company")
                    location = _ci_get(item, "location", "joblocation", default="Dhaka")
                    edu = _ci_get(item, "edurec", "education", "jobcontext")
                    exp = _ci_get(item, "experience", "exp")
                    snippet = f"Deadline: {deadline_raw} | {edu} | {exp}".strip(" |")

                    jobs.append({
                        "job_id": f"bd_{jid}",
                        "source": "Bdjobs",
                        "title": title,
                        "company": company,
                        "location": location,
                        "snippet": snippet[:400],
                        "url": f"https://jobs.bdjobs.com/jobdetails.asp?id={jid}",
                        "verified_active": True,
                    })
            except Exception as e:
                print(f"[Bdjobs API] fcat={fcat or 'all'} pg={pg} skipped ({e})")
                break

            time.sleep(0.35)

    if not jobs:
        for kw in keywords:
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

                    title = link_el.get_text(" ", strip=True)
                    href = urljoin("https://jobs.bdjobs.com/", link_el["href"])
                    id_match = re.search(r"id=(\d+)", href)
                    job_id = f"bd_{id_match.group(1)}" if id_match else f"bd_{abs(hash(href))}"

                    comp_el = card.select_one("div.comp-name-text, .company-name")
                    loc_el = card.select_one("div.locon-text-d, .location")

                    jobs.append({
                        "job_id": job_id,
                        "source": "Bdjobs",
                        "title": title,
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
# SOURCE 4: CAREERJET BD (AGGREGATOR)
# ==========================================
def scan_careerjet(keywords: list[str]) -> list[dict]:
    jobs = []
    for kw in keywords:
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

                title = link_el.get_text(" ", strip=True)
                href = urljoin("https://www.careerjet.com.bd", link_el["href"])
                comp_el = card.select_one("p.company")
                loc_el = card.select_one("ul.location li")

                jobs.append({
                    "job_id": f"cj_{abs(hash(href))}",
                    "source": "Careerjet",
                    "title": title,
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
# SOURCE 5: BANGLADESH PRIVATE & INTERNATIONAL BANK PORTALS
# ==========================================
def scan_bank_portals() -> list[dict]:
    jobs = []
    role_clause = '("Management Trainee" OR "Probationary Officer" OR "Senior Officer" OR "Finance" OR "Accounts" OR "Analyst")'
    for i in range(0, len(BANK_DOMAINS), 3):
        chunk = BANK_DOMAINS[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        loc_clause = ' ("Bangladesh" OR "Dhaka")' if any("standardchartered" in d or "hsbc" in d for d in chunk) else ""
        query = f"({site_clause}){loc_clause} {role_clause}"
        for r in run_ddgs_query(query, timelimit="m", max_results=8):
            href = r.get("href", "")
            title = r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:250]
            # For global bank portals (SCB/HSBC), enforce Bangladesh/Dhaka presence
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


# ==========================================
# SOURCE 6: GLOBAL MNC & ATS PORTALS (BANGLADESH-SCOPED)
# ==========================================
def scan_global_mnc_portals() -> list[dict]:
    """Scans Unilever, BAT, Chevron, DHL, JTI, Uber, Marico, Reckitt & ATS boards strictly for Bangladesh/Dhaka."""
    jobs = []
    role_clause = '("Finance" OR "Accounts" OR "Accountant" OR "Analyst" OR "MTO" OR "Business Development" OR "Territory" OR "AI")'
    for i in range(0, len(GLOBAL_MNC_DOMAINS), 3):
        chunk = GLOBAL_MNC_DOMAINS[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        query = f'({site_clause}) ("Bangladesh" OR "Dhaka") {role_clause}'
        for r in run_ddgs_query(query, timelimit="m", max_results=8):
            href = r.get("href", "")
            title = r.get("title", "").strip()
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


# ==========================================
# SOURCE 7: LOCAL BD COMPANIES, TELECOMS, CONGLOMERATES & MIRRORS
# ==========================================
def scan_local_company_portals() -> list[dict]:
    jobs = []
    role_clause = '("Finance" OR "Accounts" OR "Accountant" OR "Executive" OR "Analyst" OR "MTO" OR "Business Development" OR "AI")'
    for i in range(0, len(LOCAL_COMPANY_DOMAINS), 3):
        chunk = LOCAL_COMPANY_DOMAINS[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        query = f"({site_clause}) {role_clause}"
        for r in run_ddgs_query(query, timelimit="m", max_results=8):
            href = r.get("href", "")
            title = r.get("title", "").strip()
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


# ==========================================
# SOURCE 8: MAJOR EMPLOYER SPOTLIGHTS (CATCHES CV-FORM-ONLY PORTALS)
# ==========================================
def scan_big_company_spotlights() -> list[dict]:
    """
    Dedicated weekly spotlight for major BD employers (MGH, MGI, Rancon, bKash,
    Chevron, DHL, JTI, Uber, GP, Robi, Banglalink, Marico, Unilever, BAT, Nestlé, Reckitt)
    so postings on partner boards or circular sites aren't missed.
    """
    jobs = []
    year = now_dhaka().year
    spotlight_queries = [
        f'("MGH Group" OR "Meghna Group" OR "Rancon" OR "bKash" OR "Pathao" OR "Nagad") ("Dhaka" OR "Bangladesh") ("Finance" OR "Accounts" OR "MTO" OR "Analyst" OR "Business Development") ("hiring" OR "circular" OR "apply") {year}',
        f'("Chevron" OR "DHL" OR "JTI" OR "Uber" OR "Marico" OR "Nestle" OR "Reckitt") "Bangladesh" ("Finance" OR "Accounts" OR "Analyst" OR "Manager" OR "Executive" OR "Officer") ("job" OR "vacancy" OR "apply") {year}',
        f'("Unilever" OR "Grameenphone" OR "Robi" OR "Banglalink" OR "BAT Bangladesh") ("Dhaka" OR "Bangladesh") ("Finance" OR "Accounts" OR "MTO" OR "UFLP" OR "Analyst" OR "Territory" OR "AI") {year}',
    ]
    for query in spotlight_queries:
        for r in run_ddgs_query(query, timelimit="w", max_results=8):
            href = r.get("href", "")
            title = r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:300]
            company = guess_company_from_text(f"{title} {snippet}") or domain_to_name(href)
            jobs.append({
                "job_id": f"spot_{abs(hash(href))}",
                "source": "Employer Spotlight",
                "title": title,
                "company": company,
                "location": "Dhaka, Bangladesh",
                "snippet": snippet,
                "url": href,
            })
    return jobs


# ==========================================
# SOURCE 9: FACEBOOK (PUBLIC HIRING POSTS)
# ==========================================
def scan_facebook_jobs() -> list[dict]:
    jobs = []
    fb_queries = [
        'site:facebook.com "Dhaka" ("hiring" OR "vacancy" OR "apply") ("Junior Accountant" OR "Accounts Executive" OR "Executive Finance" OR "Finance Officer" OR "Senior Officer")',
        'site:facebook.com "Dhaka" ("hiring" OR "vacancy" OR "circular") ("MTO" OR "Management Trainee" OR "Probationary Officer" OR "Bangladesh Bank" OR "Assistant Director")',
        'site:facebook.com "Dhaka" ("hiring" OR "vacancy") ("Business Development" OR "Finance Analyst" OR "Business Analyst" OR "Territory Officer" OR "AI")',
    ]
    for query in fb_queries:
        for r in run_ddgs_query(query, timelimit="w", max_results=8):
            href = r.get("href", "")
            title = r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:250]
            guessed_comp = guess_company_from_text(f"{title} {snippet}")
            jobs.append({
                "job_id": f"fb_{abs(hash(href))}",
                "source": "Facebook",
                "title": title,
                "company": guessed_comp or "Facebook Post",
                "location": "Dhaka, Bangladesh",
                "snippet": snippet,
                "url": href,
            })
    return jobs


# ==========================================
# SOURCE 10: BANGLADESH GOVERNMENT & BB CIRCULARS (BANGLA + ENGLISH)
# ==========================================
def scan_govt_jobs() -> list[dict]:
    jobs = []
    year = now_dhaka().year

    govt_queries = [
        f'("Bangladesh Bank" OR "বাংলাদেশ ব্যাংক" OR "Bankers Selection Committee" OR "সমন্বিত ব্যাংক") ("Assistant Director" OR "সহকারী পরিচালক" OR "Senior Officer" OR "সিনিয়র অফিসার" OR "Officer") ("circular" OR "নিয়োগ বিজ্ঞপ্তি") {year}',
        f'(site:biddabari.com OR site:exambd.com OR site:ziggasa.com OR site:bdgovtjob.net) ("Bangladesh Bank" OR "Assistant Director" OR "সহকারী পরিচালক" OR "হিসাবরক্ষণ কর্মকর্তা" OR "নিরীক্ষক" OR "অডিটর" OR "সিনিয়র অফিসার" OR "পেট্রোবাংলা") {year}',
        f'(site:teletalk.com.bd OR site:alljobs.teletalk.com.bd) ("Accounts" OR "Accountant" OR "Finance" OR "Audit" OR "Senior Officer" OR "Assistant Director" OR "Tax" OR "হিসাব" OR "অডিটর")',
        f'(site:bpsc.gov.bd OR site:petrobangla.org.bd OR site:cga.gov.bd OR site:mof.gov.bd OR site:nbr.gov.bd OR site:bsec.gov.bd) ("circular" OR "recruitment" OR "নিয়োগ বিজ্ঞপ্তি") {year}',
        f'site:gov.bd "নিয়োগ বিজ্ঞপ্তি" ("হিসাবরক্ষণ কর্মকর্তা" OR "হিসাবরক্ষক" OR "অর্থ কর্মকর্তা" OR "নিরীক্ষক" OR "অডিটর" OR "সহকারী পরিচালক" OR "কর পরিদর্শক") {year}',
    ]

    for query in govt_queries:
        for r in run_ddgs_query(query, timelimit="m", max_results=10):
            href = r.get("href", "")
            title = r.get("title", "").strip()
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
# PURE-PYTHON PROFILE & RULE FILTER (NO AI)
# ==========================================
def filter_jobs_python(jobs: list[dict], profile: dict) -> list[dict]:
    """Weighted keyword & skill filter using only Python (allows senior/manager/director/VP/lead roles)."""
    non_job_pattern = re.compile(
        r"\b(?:sign in|log in|forgot password|privacy policy|career advice|interview tips|cookie policy|admit card|exam result|viva result|mcq question|question solution|recruitment fraud)\b",
        re.IGNORECASE,
    )
    fin_acc_bank_terms = (
        "finance", "financial", "account", "audit", "tax", "vat", "treasury",
        "bank", "credit", "billing", "payroll", "xero", "bookkeep",
        "revenue", "budget", "economics", "commerce", "bba", "mba",
        "bangladesh bank", "central bank", "bankers selection",
    )
    fresher_terms = (
        "fresher", "fresh graduate", "0-1 year", "0 to 1", "0-2 year",
        "1-2 year", "entry level", "entry-level", "junior", "trainee",
        "honors", "bachelor", "graduate", "grade-9", "grade 9",
        "9th grade", "grade-10", "grade 10", "10th grade", "uflp",
    )

    category_rules = {
        "Government Jobs": [
            "assistant director", "deputy director", "bangladesh bank",
            "bankers selection", "combined bank", "officer (general)",
            "officer (cash)", "accounts officer", "accounting officer",
            "accountant", "junior accountant", "accounts assistant",
            "finance officer", "auditor", "junior auditor", "audit officer",
            "tax inspector", "senior officer", "grade-9", "grade 9", "9th grade",
            "grade-10", "grade 10", "10th grade", "revenue officer",
            "budget officer", "assistant programmer", "data analyst",
            "management trainee", "petrobangla", "bpsc",
        ],
        "Banking & MTO": [
            "management trainee", "mto", "uflp", "strategic assistant program",
            "probationary officer", "trainee assistant officer", "tao",
            "relationship officer", "relationship manager", "credit officer",
            "credit manager", "senior officer", "assistant director", "bank",
        ],
        "Accounting & Finance": [
            "junior accountant", "senior accountant", "accounts executive",
            "executive finance", "executive - finance", "finance executive",
            "accountant", "finance officer", "accounts officer",
            "finance manager", "accounts manager", "head of finance",
            "head of accounts", "agm finance", "dgm finance", "vp finance",
            "finance director", "bookkeeper", "audit", "tax", "vat",
            "treasury", "xero", "accounting", "finance", "credit & payment",
        ],
        "Analyst & AI": [
            "finance analyst", "financial analyst", "business analyst",
            "bi analyst", "data analyst", "lead analyst", "ai lead",
            "head of ai", "ai manager", "power bi", "ai ",
            "artificial intelligence", "automation", "python",
        ],
        "BD & Territory": [
            "business development", "territory officer", "territory manager",
            "territory sales", "key account", "bd manager",
            "head of business development",
        ],
    }

    skills = [s.lower() for s in profile.get("skills", [])]
    matched = []

    for job in jobs:
        title_l = job["title"].lower()
        text_l = f"{job['title']} {job['company']} {job.get('snippet', '')}".lower()

        if not passes_quick_filter(job):
            continue
        if non_job_pattern.search(text_l):
            continue
        if has_past_deadline(text_l):
            continue

        if job.get("is_govt"):
            govt_hits = sum(3 if t in title_l else 1 for t in category_rules["Government Jobs"] if t in text_l)
            domain_ok = any(t in text_l for t in fin_acc_bank_terms) or any(
                k in text_l for k in ("assistant director", "analyst", "ai ", "petrobangla", "bangladesh bank", "bpsc")
            )
            if domain_ok and govt_hits >= 2:
                matched.append({**job, "category": "Government Jobs"})
            continue

        best_cat, best_score = None, 0
        for cat, terms in category_rules.items():
            if cat == "Government Jobs":
                continue
            score = sum(3 if t in title_l else 1 for t in terms if t in text_l)
            if score > best_score:
                best_cat, best_score = cat, score

        skill_hits = sum(1 for s in skills if s in text_l)
        fresher_hit = 1 if any(w in text_l for w in fresher_terms) else 0
        total_score = best_score + skill_hits + fresher_hit

        if best_cat and total_score >= 3:
            matched.append({**job, "category": best_cat})

    return matched


# ==========================================
# TELEGRAM NOTIFIER (WITH AUTO-CHUNKING)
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


def build_digest(matched_jobs: list[dict]) -> str:
    today = now_dhaka().strftime("%d %b %Y")
    if not matched_jobs:
        return f"<b>Daily Dhaka & Govt Job Links ({today})</b>\n\nNo new active high-match openings found today."

    grouped: dict[str, list[dict]] = {}
    for j in matched_jobs:
        cat = j.get("category", "Matched Roles")
        grouped.setdefault(cat, []).append(j)

    lines = [f"<b>Daily Dhaka & Govt Job Links ({today}) — {len(matched_jobs)} Active Matches</b>"]
    for cat, items in grouped.items():
        lines.append(f"\n<b>{html.escape(cat)} ({len(items)})</b>")
        for j in items:
            role = html.escape(j["title"])
            comp = html.escape(j["company"])
            src = html.escape(j["source"])
            url = html.escape(j["url"], quote=True)
            lines.append(f'• <a href="{url}">{role} — {comp}</a> <i>({src})</i>')

    return "\n".join(lines)


# ==========================================
# MAIN DAILY RUNNER
# ==========================================
def main():
    init_db()
    with open(PROFILE_PATH, "r", encoding="utf-8") as f:
        profile = json.load(f)

    print("Scanning Direct Career Pages, Bangladesh Bank, LinkedIn, Bdjobs, Careerjet, Banks, Global MNCs, Local Conglomerates, Employer Spotlights, Facebook, and Govt Circulars...")
    raw_jobs = []
    raw_jobs.extend(scan_direct_career_pages())
    raw_jobs.extend(scan_bangladesh_bank_direct())
    raw_jobs.extend(scan_linkedin(SEARCH_KEYWORDS))
    raw_jobs.extend(scan_bdjobs(SEARCH_KEYWORDS))
    raw_jobs.extend(scan_careerjet(SEARCH_KEYWORDS))
    raw_jobs.extend(scan_bank_portals())
    raw_jobs.extend(scan_global_mnc_portals())
    raw_jobs.extend(scan_local_company_portals())
    raw_jobs.extend(scan_big_company_spotlights())
    raw_jobs.extend(scan_facebook_jobs())
    raw_jobs.extend(scan_govt_jobs())

    candidates = []
    seen_now = set()
    for job in raw_jobs:
        dkey = normalize_key(job["title"], job["company"])
        if dkey in seen_now or is_seen(job["job_id"], job["title"], job["company"]):
            continue
        seen_now.add(dkey)

        if passes_quick_filter(job):
            candidates.append(job)
        else:
            log_job(job, status="filtered_out")

    print(f"Found {len(candidates)} new candidates. Unpacking aggregators & translating Bangla govt notices...")
    enriched_candidates = []
    for job in candidates:
        job = enrich_aggregator_job(job)
        job = enrich_and_translate_govt_job(job)
        if job.get("is_closed"):
            log_job(job, status="expired")
            continue
        enriched_candidates.append(job)

    print(f"Running pure-Python filter on {len(enriched_candidates)} active candidates...")
    py_approved = filter_jobs_python(enriched_candidates, profile)
    py_approved_ids = {j["job_id"] for j in py_approved}

    print(f"Verifying {len(py_approved)} approved links are still hiring...")
    active_approved = []
    final_seen_keys = set()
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

    log_daily_run(len(active_approved))
    send_telegram(build_digest(active_approved))
    print(f"Done! Sent {len(active_approved)} active links to Telegram.")

    if now_dhaka().weekday() == 4:
        weekly_total = get_sent_count_last_days(7)
        send_telegram(f"<b>Weekly Rollup:</b> Sent <b>{weekly_total}</b> active Dhaka & Govt job links in the last 7 days.")


if __name__ == "__main__":
    main()