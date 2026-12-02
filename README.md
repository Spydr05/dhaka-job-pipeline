# Automated Job Aggregation & Monitoring Pipeline

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Sources](https://img.shields.io/badge/Ingestion-11%20Channels-informational)
![Filter](https://img.shields.io/badge/Filtering-Config--Driven%20Python%20Rules-brightgreen)
![Schedule](https://img.shields.io/badge/Automation-Daily%20CI%2FCD%20(GitHub%20Actions)-orange)

A serverless, config-driven Python ETL and monitoring pipeline that aggregates active private-sector and public-sector job openings every evening at 9:00 PM (UTC+6). It pulls from structured ATS APIs, direct HTML career boards, REST endpoints, and scoped search feeds, unpacks syndicated aggregator links, translates Bangla notices into English, scores matches deterministically against a user-defined `config.json` (zero LLM API cost), and delivers deduplicated HTML digests via Telegram.

---

### Daily Categorized Telegram Digest
<img width="432" height="330" alt="digest-preview" src="https://github.com/user-attachments/assets/23f43960-7e78-4b33-a0ee-d59efef89d9f" />


### Automated Daily CI/CD Runs (GitHub Actions)
<img width="1240" height="407" alt="actions-proof" src="https://github.com/user-attachments/assets/3793ea38-be1a-4c11-9c41-f7ae99324b1d" />


### Production Workflow Repository
<img width="1381" height="516" alt="production-repository" src="https://github.com/user-attachments/assets/199318d1-e140-42aa-9e19-d2c0c421efec" />
---

## Data Sources (11 Ingestion Channels)

All target employers, domains, category IDs, and keywords are injected dynamically from `config.json`:

| Channel | Extraction Method & Capabilities |
|---|---|
| **Structured ATS APIs** | Direct JSON ingestion from user-configured Recruitee (`/api/offers/`) and SmartRecruiters public posting endpoints with HTML fallback and region filtering |
| **Direct HTML Career Boards** | Card-by-card scraping of static corporate career pages with per-card deadline extraction and reused-URL tracking |
| **Public Table Portals** | Automated HTML table parsing for tabular public-sector recruitment boards with active-deadline validation |
| **LinkedIn Public Feed** | 24-hour regional job ingestion with automated unpacking of third-party syndicated listings to extract the real hiring organization and deadline |
| **Bdjobs REST API** | Category-targeted JSON ingestion driven by configured category IDs (`fcat`), backed by a static HTML fallback |
| **Careerjet Aggregator** | Date-sorted regional job feed driven by configured search keywords |
| **Global ATS Platforms** | Region-scoped discovery across major ATS hosts (Greenhouse, Lever, Workday, SmartRecruiters, Recruitee, Workable, Ashby, Freshteam) |
| **Target Domains & Job Mirrors** | Scoped sweeps across user-defined employer career domains and static regional job mirrors with regex employer extraction |
| **Employer Watchlist Spotlights** | Weekly cross-platform sweeps for configured employer groups to capture openings mirrored outside primary company sites |
| **Social Hiring Posts** | Public regional recruitment discovery on Facebook with automated company-name parsing |
| **Public-Sector Circulars** | 30-day lookback across `.gov.bd` portals, Teletalk, and circular trackers with automated Bangla-to-English translation and Bengali numeral/date parsing |

---

## Pipeline Architecture

```text
[config.json: Sources, Watchlists, Keywords, Scoring & Exclusion Rules]
                                │
                                ▼
  [11 Ingestion Channels: ATS JSON APIs + Direct HTML + REST + Search]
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

## Configuration

All source endpoints, ATS slugs, employer watchlists, search keywords, category scoring weights, skills, exclusions, and Bangla glossary mappings are decoupled from the engine in `config.json` (see `config.example.json` for the full schema). Runtime credentials (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) are supplied via environment variables or GitHub Actions Secrets.

---

## Tech Stack
- **Language:** Python 3.12
- **Extraction & Parsing:** `requests`, `BeautifulSoup4`, `ddgs`
- **Translation & Normalization:** `deep-translator`, custom Bangla regex & numeral/date parser
- **State Persistence:** SQLite (`sqlite3`)
- **CI/CD & Delivery:** GitHub Actions (`cron`, `concurrency` locking, `git pull --rebase`), Telegram Bot API
