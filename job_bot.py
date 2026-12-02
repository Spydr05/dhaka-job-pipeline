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
# CORE ENGINE CONSTANTS (NO EMPLOYER OR ROLE TARGETS)
# ==========================================
load_dotenv()

CONFIG_PATH = os.environ.get("JOB_BOT_CONFIG", "config.json")
DB_PATH = os.environ.get("JOB_BOT_DB", "jobs.db")
DHAKA_TZ = timezone(timedelta(hours=6))

DEFAULT_AGGREGATORS = (
    "nextjobz",
    "bdjobs",
    "skill.jobs",
    "dhakacareers",
    "jobxprss",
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
    "সরকারি চাকরি": "Public Sector Job",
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
        print(f"Missing {path}. Copy config.example.json to {path} and configure your targets.")
        sys.exit(1)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_or_clause(terms: list[str], fallback: str = "Executive") -> str:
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
# DATABASE (DEDUPLICATION & RUN TELEMETRY)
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
# HELPER FILTERS, PARSERS & LIVE VERIFICATION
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


def is_aggregator_company(company: str, config: dict) -> bool:
    comp_l = (company or "").strip().lower()
    aggregators = config.get("sources", {}).get("aggregator_names", DEFAULT_AGGREGATORS)
    return any(agg.lower() in comp_l for agg in aggregators)


def is_mirror_url(url: str, config: dict) -> bool:
    host = urlparse(url).netloc.lower()
    mirrors = config.get("sources", {}).get("mirror_domains", [])
    return any(m.lower() in host for m in mirrors)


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


def guess_company_from_text(text: str, config: dict) -> str | None:
    text_l = (text or "").lower()
    for emp in config.get("known_employers", []):
        if emp.lower() in text_l:
            return emp

    patterns = (
        r"(?:Company|Employer|Organization|Ministry|Authority)\s*[:\-]\s*([A-Z][A-Za-z0-9 &.,'()-]{2,50})",
        r"\bat\s+([A-Z][A-Za-z0-9 &.,'-]{2,40}(?:\s+(?:Ltd\.?|Limited|PLC|Group|Bangladesh|Authority|Commission))?)",
    )
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            candidate = m.group(1).strip(" .,-|")
            if candidate and not is_aggregator_company(candidate, config) and candidate.lower() not in ("dhaka", "bangladesh", "facebook"):
                return candidate
    return None


def enrich_aggregator_job(job: dict, config: dict) -> dict:
    if job["source"] != "LinkedIn" or not is_aggregator_company(job["company"], config):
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
                            if extracted_comp and not is_aggregator_company(extracted_comp, config):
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
        if is_aggregator_company(job["company"], config):
            job["company"] = guess_company_from_text(job["snippet"], config) or "Confidential (via Aggregator)"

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


def domain_to_name(url: str, config: dict) -> str:
    host = urlparse(url).netloc.lower().replace("www.", "")
    for dom, friendly in config.get("domain_display_names", {}).items():
        if dom.lower() in host:
            return friendly
    parts = host.split(".")
    if host.endswith(".bdjobs.com") and len(parts) >= 3:
        return parts[0].upper()
    if host.endswith(".teletalk.com.bd") and len(parts) >= 4:
        return f"{parts[0].upper()} (Teletalk)"
    if host.endswith(".gov.bd") and len(parts) >= 3:
        return f"{parts[0].upper()} (Govt)"
    if any(ats in host for ats in ("taleo.net", "freshteam.com", "recruitee.com")):
        return parts[0].replace("-", " ").title()
    return parts[0].replace("-", " ").title() if parts else "Portal"


def run_ddgs_query(query: str, timelimit: str | None = "w", max_results: int = 8) -> list[dict]:
    try:
        kwargs = {"max_results": max_results}
        if timelimit:
            kwargs["timelimit"] = timelimit
        with DDGS() as ddgs:
            return list(ddgs.text(query, **kwargs) or [])
    except Exception as e:
        print(f"[WebSearch] Skipped query ({e})")
        return []
    finally:
        time.sleep(random.uniform(2.2, 4.0))


# ==========================================
# CHANNEL 1: STRUCTURED ATS APIS (RECRUITEE & SMARTRECRUITERS)
# ==========================================
def scan_structured_ats_portals(config: dict) -> list[dict]:
    """Pulls live structured JSON listings from user-configured Recruitee and SmartRecruiters portals."""
    jobs = []
    today = now_dhaka().date()
    sources = config.get("sources", {})
    region_terms = [r.lower() for r in config.get("region_keywords", ["bangladesh", "dhaka"])]
    default_loc = config.get("search_location", "Dhaka, Bangladesh")

    # 1. Recruitee JSON API with HTML fallback
    for cfg in sources.get("recruitee_portals", []):
        company = cfg["company"]
        base_url = cfg["base_url"].rstrip("/")
        require_region = cfg.get("require_region_match", True)
        api_url = f"{base_url}/api/offers/"
        collected = 0

        try:
            resp = safe_get(api_url, timeout=15, extra_headers={"Accept": "application/json"})
            if resp.status_code == 200:
                for offer in resp.json().get("offers", []):
                    if offer.get("status") not in (None, "published"):
                        continue

                    close_at = offer.get("close_time") or ""
                    if close_at:
                        parsed_close = parse_single_date(close_at[:10])
                        if parsed_close and parsed_close < today:
                            continue

                    loc_blob = " ".join(
                        str(offer.get(k) or "") for k in ("location", "city", "country", "state_name", "department")
                    ).lower()
                    is_remote = bool(offer.get("remote"))
                    if require_region and not is_remote and not any(r in loc_blob for r in region_terms):
                        continue

                    title = (offer.get("title") or "").strip()
                    careers_url = offer.get("careers_url") or f"{base_url}/o/{offer.get('slug', '')}"
                    if not title or not careers_url:
                        continue

                    raw_desc = f"{offer.get('department') or ''} | {offer.get('description') or ''} {offer.get('requirements') or ''}"
                    clean_desc = " ".join(BeautifulSoup(raw_desc, "html.parser").get_text(" ", strip=True).split())

                    jobs.append({
                        "job_id": f"rec_{offer.get('id') or abs(hash(careers_url))}",
                        "source": "Recruitee ATS",
                        "title": title[:160],
                        "company": company,
                        "location": offer.get("location") or default_loc,
                        "snippet": clean_desc[:700],
                        "url": careers_url,
                        "verified_active": True,
                    })
                    collected += 1
                print(f"[Recruitee API] {company}: found {collected} active offer(s)")
                continue
        except Exception as e:
            print(f"[Recruitee API] {company} skipped ({e}), trying HTML fallback")

        try:
            resp = safe_get(base_url, timeout=15)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.find_all("a", href=True):
                    href = urljoin(base_url, a["href"]).split("?")[0]
                    if "/o/" not in href:
                        continue
                    card = a.find_parent(["li", "tr", "div"])
                    card_text = " ".join(card.get_text(" ", strip=True).split()) if card else a.get_text(" ", strip=True)
                    if require_region and not any(r in card_text.lower() for r in (*region_terms, "remote")):
                        continue
                    title = " ".join(a.get_text(" ", strip=True).split())
                    if len(title) > 3:
                        jobs.append({
                            "job_id": f"rec_html_{abs(hash(href))}",
                            "source": "Direct Career Page",
                            "title": title[:160],
                            "company": company,
                            "location": default_loc,
                            "snippet": card_text[:600],
                            "url": href,
                        })
        except Exception as e:
            print(f"[Recruitee HTML] {company} error: {e}")

    # 2. SmartRecruiters Public JSON API
    for cfg in sources.get("smartrecruiters_portals", []):
        company = cfg["company"]
        cid = cfg["company_id"]
        require_region = cfg.get("require_region_match", True)
        api_url = f"https://api.smartrecruiters.com/v1/companies/{cid}/postings?limit=100"
        collected = 0

        try:
            resp = safe_get(api_url, timeout=15, extra_headers={"Accept": "application/json"})
            if resp.status_code == 200:
                for item in resp.json().get("content", []):
                    title = (item.get("name") or "").strip()
                    pid = item.get("id")
                    loc_obj = item.get("location") or {}
                    loc_str = ", ".join(filter(None, [loc_obj.get("city"), loc_obj.get("country")]))
                    if require_region and loc_str and not any(r in loc_str.lower() for r in (*region_terms, "bd", "remote")):
                        continue
                    if not title or not pid:
                        continue
                    dept = (item.get("department") or {}).get("label", "")
                    exp = (item.get("experienceLevel") or {}).get("label", "")
                    jobs.append({
                        "job_id": f"sr_{pid}",
                        "source": "SmartRecruiters ATS",
                        "title": title[:160],
                        "company": company,
                        "location": loc_str or default_loc,
                        "snippet": f"{dept} | {exp}".strip(" |"),
                        "url": f"https://jobs.smartrecruiters.com/{cid}/{pid}",
                        "verified_active": True,
                    })
                    collected += 1
                print(f"[SmartRecruiters API] {company}: found {collected} active listing(s)")
        except Exception as e:
            print(f"[SmartRecruiters API] {company} error: {e}")

    return jobs


# ==========================================
# CHANNEL 2: DIRECT STATIC HTML CAREER BOARDS
# ==========================================
def scan_direct_career_pages(config: dict) -> list[dict]:
    jobs = []
    today = now_dhaka().date()
    region_terms = [r.lower() for r in config.get("region_keywords", ["bangladesh", "dhaka"])]
    default_loc = config.get("search_location", "Dhaka, Bangladesh")
    generic_labels = {
        "apply", "apply now", "view details", "details", "read more",
        "more", "more details", "career", "careers", "home",
        "see more", "job portal", "all jobs", "log in", "create an account",
        "view all open roles", "view open positions", "explore open jobs",
        "see all jobs", "see available positions",
    }

    for cfg in config.get("sources", {}).get("direct_career_pages", []):
        company = cfg["company"]
        page_url = cfg["url"]
        path_hints = tuple(h.lower() for h in cfg.get("job_path_hints", ()))
        require_region = cfg.get("require_region_match", False)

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

                if require_region and not any(r in f"{card_text} {href}".lower() for r in region_terms):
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
                        "location": default_loc,
                        "snippet": card_text[:600],
                        "url": href,
                    }

            print(f"[Direct Careers] {company}: found {len(found_by_url)} active listing(s)")
            jobs.extend(found_by_url.values())
        except Exception as e:
            print(f"[Direct Careers] Error on {company}: {e}")

    return jobs


# ==========================================
# CHANNEL 3: PUBLIC HTML TABLE PORTALS (CONFIG-DRIVEN)
# ==========================================
def scan_public_table_portals(config: dict) -> list[dict]:
    """Parses tabular public-sector recruitment portals defined in config.json."""
    jobs = []
    today = now_dhaka().date()
    default_loc = config.get("search_location", "Dhaka, Bangladesh")

    for cfg in config.get("sources", {}).get("public_table_portals", []):
        base_url = cfg["url"]
        source_label = cfg.get("source_label", "Public Recruitment Portal")
        default_org = cfg.get("default_organization", "Public Authority")
        is_govt = bool(cfg.get("is_govt", True))

        try:
            resp = safe_get(base_url, timeout=20)
            if resp.status_code != 200:
                print(f"[Table Portal] {source_label} HTTP {resp.status_code}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")
            for row in soup.select("tr"):
                cells = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
                if len(cells) < 2:
                    continue

                row_text = " | ".join(cells)
                if any(h in row_text.lower() for h in ("post name", "job title")) or cells[0].lower() == "sl":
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
                org = non_date_cells[1] if len(non_date_cells) > 1 and "apply" not in non_date_cells[1].lower() else default_org

                jobs.append({
                    "job_id": f"tbl_{abs(hash(title + org + base_url))}",
                    "source": source_label,
                    "title": title,
                    "company": org,
                    "location": default_loc,
                    "snippet": f"{source_label}: {row_text}",
                    "url": href,
                    "is_govt": is_govt,
                    "verified_active": True,
                })
        except Exception as e:
            print(f"[Table Portal] Error on {source_label}: {e}")

    return jobs


# ==========================================
# CHANNEL 4: LINKEDIN (PUBLIC 24-HOUR FEED)
# ==========================================
def scan_linkedin(config: dict) -> list[dict]:
    if not config.get("sources", {}).get("enable_linkedin", True):
        return []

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
                jobs.append({
                    "job_id": f"li_{raw_url.rstrip('/').split('-')[-1]}",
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
# CHANNEL 5: BDJOBS (CATEGORY API + HTML FALLBACK)
# ==========================================
def _ci_get(d: dict, *keys: str, default: str = "") -> str:
    lower_map = {k.lower(): v for k, v in d.items()}
    for k in keys:
        val = lower_map.get(k.lower())
        if val not in (None, ""):
            return str(val).strip()
    return default


def scan_bdjobs(config: dict) -> list[dict]:
    if not config.get("sources", {}).get("enable_bdjobs", True):
        return []

    jobs, seen_ids = [], set()
    today = now_dhaka().date()
    bd_headers = {
        "Referer": "https://jobs.bdjobs.com/",
        "Origin": "https://jobs.bdjobs.com",
        "Accept": "application/json, text/plain, */*",
    }

    for fcat, max_pg in config.get("bdjobs_categories", [["", 2]]):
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
# CHANNEL 6: CAREERJET AGGREGATOR
# ==========================================
def scan_careerjet(config: dict) -> list[dict]:
    if not config.get("sources", {}).get("enable_careerjet", True):
        return []

    jobs = []
    city = config.get("search_city", "Dhaka")
    for kw in config.get("search_keywords", []):
        url = f"https://www.careerjet.com.bd/search/jobs?s={quote_plus(kw)}&l={quote_plus(city)}&sort=date"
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
                    "location": loc_el.get_text(" ", strip=True) if loc_el else city,
                    "snippet": "",
                    "url": href,
                })
        except Exception as e:
            print(f"[Careerjet] Error on '{kw}': {e}")
        time.sleep(random.uniform(1.0, 2.0))
    return jobs


# ==========================================
# CHANNELS 7-11: CONFIG-DRIVEN ATS, DOMAIN, SPOTLIGHT, SOCIAL & GOVT SCANNERS
# ==========================================
def scan_global_ats_domains(config: dict) -> list[dict]:
    """Scans global ATS platforms & international portals strictly scoped to configured region keywords."""
    jobs = []
    domains = config.get("sources", {}).get("global_ats_domains", [])
    region_terms = config.get("region_keywords", ["Bangladesh", "Dhaka"])
    region_clause = build_or_clause(region_terms, fallback="Bangladesh")
    role_clause = build_or_clause(config.get("portal_role_terms", config.get("search_keywords", [])[:6]))
    default_loc = config.get("search_location", "Dhaka, Bangladesh")

    for i in range(0, len(domains), 3):
        chunk = domains[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        for r in run_ddgs_query(f"({site_clause}) {region_clause} {role_clause}", timelimit="m", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:300]
            if not any(rt.lower() in f"{title} {snippet} {href}".lower() for rt in region_terms):
                continue
            jobs.append({
                "job_id": f"ats_{abs(hash(href))}",
                "source": "Global ATS Portal",
                "title": title,
                "company": guess_company_from_text(f"{title} {snippet}", config) or domain_to_name(href, config),
                "location": default_loc,
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_target_domains(config: dict) -> list[dict]:
    """Scans user-defined local employer domains and static job mirrors from config.json."""
    jobs = []
    sources = config.get("sources", {})
    domains = list(sources.get("target_company_domains", [])) + list(sources.get("mirror_domains", []))
    role_clause = build_or_clause(config.get("portal_role_terms", config.get("search_keywords", [])[:6]))
    default_loc = config.get("search_location", "Dhaka, Bangladesh")

    for i in range(0, len(domains), 3):
        chunk = domains[i : i + 3]
        site_clause = " OR ".join(f"site:{d}" for d in chunk)
        for r in run_ddgs_query(f"({site_clause}) {role_clause}", timelimit="m", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:300]
            company = domain_to_name(href, config)
            if is_mirror_url(href, config):
                company = guess_company_from_text(f"{title} {snippet}", config) or company
            jobs.append({
                "job_id": f"dom_{abs(hash(href))}",
                "source": "Company Portal",
                "title": title,
                "company": company,
                "location": default_loc,
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_employer_spotlights(config: dict) -> list[dict]:
    """Weekly sweep for user-defined employer watchlists to catch cross-posted vacancies."""
    jobs = []
    year = now_dhaka().year
    groups = config.get("sources", {}).get("employer_spotlight_groups", [])
    region_clause = build_or_clause(config.get("region_keywords", ["Dhaka", "Bangladesh"]))
    role_clause = build_or_clause(config.get("portal_role_terms", config.get("search_keywords", [])[:6]))
    default_loc = config.get("search_location", "Dhaka, Bangladesh")

    for group in groups:
        if not group:
            continue
        emp_clause = build_or_clause(group)
        query = f'{emp_clause} {region_clause} {role_clause} ("hiring" OR "circular" OR "apply" OR "vacancy") {year}'
        for r in run_ddgs_query(query, timelimit="w", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:300]
            jobs.append({
                "job_id": f"spot_{abs(hash(href))}",
                "source": "Employer Watchlist",
                "title": title,
                "company": guess_company_from_text(f"{title} {snippet}", config) or domain_to_name(href, config),
                "location": default_loc,
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_facebook_jobs(config: dict) -> list[dict]:
    if not config.get("sources", {}).get("enable_facebook", True):
        return []

    jobs = []
    city = config.get("search_city", "Dhaka")
    default_loc = config.get("search_location", "Dhaka, Bangladesh")
    keywords = config.get("search_keywords", [])

    for i in range(0, min(len(keywords), 15), 5):
        kw_clause = build_or_clause(keywords[i : i + 5])
        query = f'site:facebook.com "{city}" ("hiring" OR "vacancy" OR "apply" OR "circular") {kw_clause}'
        for r in run_ddgs_query(query, timelimit="w", max_results=8):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            snippet = r.get("body", "")[:250]
            jobs.append({
                "job_id": f"fb_{abs(hash(href))}",
                "source": "Facebook",
                "title": title,
                "company": guess_company_from_text(f"{title} {snippet}", config) or "Social Post",
                "location": default_loc,
                "snippet": snippet,
                "url": href,
            })
    return jobs


def scan_govt_jobs(config: dict) -> list[dict]:
    sources = config.get("sources", {})
    if not sources.get("enable_govt_circulars", True):
        return []

    jobs = []
    year = now_dhaka().year
    default_loc = config.get("search_location", "Dhaka, Bangladesh")
    govt_domains = sources.get("govt_domains", ["bpsc.gov.bd", "alljobs.teletalk.com.bd", "teletalk.com.bd"])
    tracker_domains = sources.get("govt_tracker_domains", ["biddabari.com", "exambd.com", "ziggasa.com", "bdgovtjob.net"])
    en_clause = build_or_clause(config.get("govt_keywords_en", ["Officer", "Assistant Director"]))
    bn_clause = build_or_clause(config.get("govt_keywords_bn", ["নিয়োগ বিজ্ঞপ্তি", "কর্মকর্তা"]))

    govt_queries = []
    if govt_domains:
        site_clause = " OR ".join(f"site:{d}" for d in govt_domains)
        govt_queries.append(f"({site_clause}) {en_clause} {year}")
    govt_queries.append(f'site:gov.bd "নিয়োগ বিজ্ঞপ্তি" {bn_clause} {year}')
    if tracker_domains:
        tracker_clause = " OR ".join(f"site:{d}" for d in tracker_domains)
        govt_queries.append(f"({tracker_clause}) ({en_clause} OR {bn_clause}) {year}")

    for query in govt_queries:
        for r in run_ddgs_query(query, timelimit="m", max_results=10):
            href, title = r.get("href", ""), r.get("title", "").strip()
            if not href or not title:
                continue
            jobs.append({
                "job_id": f"gov_{abs(hash(href))}",
                "source": "Public Circular",
                "title": title,
                "company": domain_to_name(href, config),
                "location": default_loc,
                "snippet": r.get("body", "")[:350],
                "url": href,
                "is_govt": True,
            })
    return jobs


# ==========================================
# DETERMINISTIC CONFIG-DRIVEN SCORING ENGINE
# ==========================================
def filter_jobs_python(jobs: list[dict], config: dict) -> list[dict]:
    non_job_pattern = re.compile(
        r"\b(?:sign in|log in|forgot password|privacy policy|career advice|interview tips|cookie policy|admit card|exam result|viva result|mcq question|question solution|recruitment fraud)\b",
        re.IGNORECASE,
    )

    category_rules: dict[str, list[str]] = config.get("category_rules", {})
    govt_cat = config.get("govt_category_name", "Public Sector")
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
                "link_preview_options": {"is_disabled": True},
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
# MAIN DAILY PIPELINE
# ==========================================
def main():
    init_db()
    config = load_config(CONFIG_PATH)

    print("Running multi-channel config-driven ETL pipeline...")
    raw_jobs = []
    raw_jobs.extend(scan_structured_ats_portals(config))
    raw_jobs.extend(scan_direct_career_pages(config))
    raw_jobs.extend(scan_public_table_portals(config))
    raw_jobs.extend(scan_linkedin(config))
    raw_jobs.extend(scan_bdjobs(config))
    raw_jobs.extend(scan_careerjet(config))
    raw_jobs.extend(scan_global_ats_domains(config))
    raw_jobs.extend(scan_target_domains(config))
    raw_jobs.extend(scan_employer_spotlights(config))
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
        job = enrich_aggregator_job(job, config)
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
