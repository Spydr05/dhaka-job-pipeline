# Automated Job Aggregation & Monitoring Pipeline (Dhaka & Bangladesh Govt Circulars)

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Sources](https://img.shields.io/badge/Ingestion-11%20Channels-informational)
![Filter](https://img.shields.io/badge/Filtering-Zero--AI%20Python%20Rules-brightgreen)
![Schedule](https://img.shields.io/badge/Automation-Daily%20CI%2FCD%20(GitHub%20Actions)-orange)
![Source](https://img.shields.io/badge/Source%20Code-Private%20(Portfolio%20Showcase)-lightgrey)

A serverless Python ETL and monitoring pipeline that tracks active corporate, banking, multinational, and Bangladesh government job openings every evening at 9:00 PM (UTC+6). It unpacks syndicated aggregator links, translates Bangla government circulars into English, filters roles with a deterministic scoring engine (zero LLM API cost), and delivers deduplicated HTML digests via Telegram.

> **Repository Note:** Production source code, employer endpoints, and personal filter configurations are maintained in a private repository to prevent unauthorized cloning and protect scraping stability. Full codebase walkthroughs are available upon request during interviews.

---

## Live Output & Production Proof

### Daily Categorized Telegram Digest
<img width="451" height="856" alt="digest-preview png" src="https://github.com/user-attachments/assets/dba6e85b-da7f-4afc-b8e3-3b3f0281511c" />

### Automated Daily CI/CD Runs (GitHub Actions)
<img width="1240" height="407" alt="actions-proof png" src="https://github.com/user-attachments/assets/737c9a5f-05a8-4ed6-b54a-8b8e7ea36d8b" />


---

## Problem Solved
Job monitoring in Bangladesh is fragmented across corporate career pages, REST APIs, third-party syndicators that mask the real hiring company, and Bangla government circulars with non-standard date formats. Manual checking leads to missed deadlines and noisy duplicates.

This pipeline automates the full lifecycle:
- **Zero manual effort:** Runs daily in the cloud via GitHub Actions `cron` with no local machine required.
- **Zero recurring cost:** Pure-Python weighted scoring and free translation replace paid LLM API calls.
- **High signal-to-noise:** Deduplicates across runs using SQLite, strips expired deadlines (English and Bangla), and verifies live URLs before alerting.

---

## Data Sources (11 Ingestion Channels)

| Channel | Coverage & Extraction Method |
|---|---|
| **Direct Corporate Career Boards** | Card-by-card HTML scraping of Eskayef Pharmaceuticals, Robi Axiata, BAT Bangladesh, Pathao, Square Pharmaceuticals, and Renata PLC with per-card deadline checks |
| **Bangladesh Bank & BSC Portal** | Direct HTML table scraping of `erecruitment.bb.org.bd` for Bangladesh Bank and Bankers' Selection Committee combined bank circulars |
| **Bdjobs REST API** | Category-targeted JSON ingestion (`Accounting/Finance`, `Banking`, `IT/AI`, `Marketing/BD`) with static HTML fallback |
| **LinkedIn** | 24-hour Dhaka job feed with automated unpacking of syndicated aggregator posts (e.g., NextJobz) to uncover the real hiring employer |
| **Global MNC & ATS Portals** | Bangladesh/Dhaka-scoped tracking across Unilever, BAT, Chevron, DHL, JTI, Uber, Marico, Reckitt, Greenhouse, Lever, Workday, and SmartRecruiters |
| **Local Conglomerates & Telecoms** | Coverage of Grameenphone, Banglalink (Oracle HCM), bKash, Nagad, Chaldal, ShopUp, BRAC, MGH Group, MGI, Rancon, Nestlé, Berger, Incepta, Beximco, ACI, and Walton |
| **Private & International Banks** | BRAC Bank, City Bank, EBL, Dutch-Bangla Bank, Prime Bank, MTB, UCB, Bank Asia, Dhaka Bank, Pubali Bank, Standard Chartered, and HSBC |
| **Major Employer Spotlights** | Weekly sweeps capturing openings hosted on partner boards when corporate sites only provide CV forms |
| **Bangladesh Govt Circulars** | 30-day lookback across Teletalk (`alljobs.teletalk.com.bd`), BPSC, Petrobangla, CGA, Ministry of Finance, NBR, BSEC, and `.gov.bd` notices |
| **Careerjet BD** | Date-sorted Dhaka aggregator feed |
| **Facebook Hiring Posts** | Public Dhaka recruitment discovery with regex-based employer extraction |

---

## Pipeline Architecture

```text
[11 Data Sources: Direct HTML + REST APIs + Scoped Search]
                          │
                          ▼
        [Quick Filter & SQLite Deduplication (jobs.db)]
                          │
                          ▼
   [Enrichment: Aggregator Unpacking & Bangla → English Translation]
                          │
                          ▼
[Pure-Python Weighted Scoring, Categorization & Live URL Verification]
                          │
                          ▼
[Auto-Chunked Telegram HTML Digest + Friday Rollup + Git State Commit]
```

---

## Selected Technical Highlights (Illustrative Excerpts)

To demonstrate code structure without exposing live scraper configurations, two core utility patterns are highlighted below:

### 1. Bangla Numeral & Multi-Deadline Normalization
Multi-job corporate pages and Bangla government circulars often mix expired and active dates or use Bengali digits (`০-৯`). The pipeline normalizes Bangla numerals and month names, then evaluates the *latest* deadline on the page so active listings aren't dropped alongside older ones:

```python
BANGLA_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

def normalize_bangla_dates(text: str) -> str:
    out = (text or "").translate(BANGLA_DIGITS)
    for bn_month, en_month in BANGLA_MONTHS.items():
        out = out.replace(bn_month, en_month)
    return out

# Rejects a page only when the latest explicit deadline has passed
is_expired = bool(found_dates) and max(found_dates) < today
```

### 2. Reused-URL & Cross-Source Deduplication
Employers frequently repost vacancies on the same URL months later, while multiple boards syndicate the same role. The pipeline normalizes `title + company` keys in SQLite (`jobs.db`) while incorporating the active deadline into direct-board IDs so reopened roles resurface automatically:

```python
def normalize_key(title: str, company: str) -> str:
    clean = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
    return f"{clean(title)}::{clean(company)}"
```

---

## Tech Stack
- **Language:** Python 3.12
- **Extraction & Parsing:** `requests`, `BeautifulSoup4`, `ddgs`
- **Translation & Normalization:** `deep-translator`, custom Bangla regex & numeral parser
- **State Persistence:** SQLite (`sqlite3`)
- **CI/CD & Delivery:** GitHub Actions (`cron`, `concurrency` locking, `git pull --rebase`), Telegram Bot API

---

© 2026 Shadman Shafi. All rights reserved. Shared for portfolio review only.
