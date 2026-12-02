# Automated Job Aggregation & Monitoring Pipeline (Dhaka & Govt Circulars)

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Sources](https://img.shields.io/badge/Ingestion-11%20Channels-informational)
![Filter](https://img.shields.io/badge/Filtering-Config--Driven%20Python%20Rules-brightgreen)
![Schedule](https://img.shields.io/badge/Automation-Daily%20CI%2FCD%20(GitHub%20Actions)-orange)

A serverless, config-driven Python ETL and monitoring pipeline that tracks active corporate, banking, multinational, and Bangladesh government job openings every evening at 9:00 PM (UTC+6). It unpacks syndicated aggregator links, translates Bangla government circulars into English, scores roles deterministically against a user-defined `config.json` (zero LLM API cost), and delivers deduplicated HTML digests via Telegram.

---

## Live Output & Production Proof

### Daily Categorized Telegram Digest
<img width="432" height="330" alt="digest-preview" src="https://github.com/user-attachments/assets/23f43960-7e78-4b33-a0ee-d59efef89d9f" />


### Automated Daily CI/CD Runs (GitHub Actions)
<img width="1240" height="407" alt="actions-proof" src="https://github.com/user-attachments/assets/3793ea38-be1a-4c11-9c41-f7ae99324b1d" />


### Production Workflow Repository
<img width="1381" height="516" alt="production-repository" src="https://github.com/user-attachments/assets/199318d1-e140-42aa-9e19-d2c0c421efec" />


---

## Data Sources (11 Ingestion Channels)

| Channel | Coverage & Extraction Method |
|---|---|
| **Direct Corporate Career Boards** | Card-by-card HTML scraping of major employer career portals (Eskayef, Robi Axiata, BAT Bangladesh, Pathao, Square Pharmaceuticals, Renata PLC) with per-card deadline parsing |
| **Bangladesh Bank & BSC Portal** | Direct HTML table scraping of `erecruitment.bb.org.bd` for central bank and combined public-sector recruitment circulars |
| **Bdjobs REST API** | Category-targeted JSON ingestion driven by user-configured category IDs (`fcat`), with static HTML fallback |
| **LinkedIn** | 24-hour Dhaka job feed with automated unpacking of syndicated aggregator posts (e.g., NextJobz) to extract the actual hiring employer and deadline |
| **Global MNC & ATS Portals** | Bangladesh/Dhaka-scoped tracking across Unilever, BAT, Chevron, DHL, JTI, Uber, Marico, Reckitt, Greenhouse, Lever, Workday, and SmartRecruiters |
| **Local Conglomerates & Telecoms** | Coverage of Grameenphone, Banglalink (Oracle HCM), bKash, Nagad, Chaldal, ShopUp, BRAC, MGH Group, MGI, Rancon, Nestlé, Berger, Incepta, Beximco, ACI, and Walton |
| **Private & International Banks** | BRAC Bank, City Bank, EBL, Dutch-Bangla Bank, Prime Bank, MTB, UCB, Bank Asia, Dhaka Bank, Pubali Bank, Standard Chartered, and HSBC |
| **Major Employer Spotlights** | Targeted weekly sweeps catching vacancies hosted on partner boards when corporate sites only expose CV forms |
| **Bangladesh Govt Circulars** | 30-day lookback across Teletalk (`alljobs.teletalk.com.bd`), BPSC, `.gov.bd` portals, and Bangla circular trackers with automated Bangla-to-English translation |
| **Careerjet BD** | Date-sorted Dhaka aggregator feed |
| **Facebook Hiring Posts** | Public Dhaka recruitment discovery with regex-based employer extraction |

---

## Pipeline Architecture

```text
[config.json: User Keywords, Categories, Skills & Exclusion Rules]
                                │
                                ▼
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

## Configuration

All search terms, category scoring weights, target locations, skills, exclusions, and Bangla glossary overrides are decoupled from the engine in `config.json` (see `config.example.json` for schema). Telegram credentials (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) are injected at runtime via environment variables or GitHub Actions Secrets.

---

## Tech Stack
- **Language:** Python 3.12
- **Extraction & Parsing:** `requests`, `BeautifulSoup4`, `ddgs`
- **Translation & Normalization:** `deep-translator`, custom Bangla regex & numeral parser
- **State Persistence:** SQLite (`sqlite3`)
- **CI/CD & Delivery:** GitHub Actions (`cron`, `concurrency` locking, `git pull --rebase`), Telegram Bot API
