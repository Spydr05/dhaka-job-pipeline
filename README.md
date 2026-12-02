# Automated Job Aggregation & Monitoring Pipeline (Dhaka & Bangladesh Govt Circulars)

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Sources](https://img.shields.io/badge/Ingestion-11%20Channels-informational)
![Filter](https://img.shields.io/badge/Filtering-Zero--AI%20Python%20Rules-brightgreen)
![Schedule](https://img.shields.io/badge/Automation-Daily%20CI%2FCD%20(GitHub%20Actions)-orange)

A serverless Python ETL and monitoring pipeline that tracks active corporate, banking, multinational, and Bangladesh government job openings every evening at 9:00 PM (UTC+6). It unpacks syndicated aggregator links, translates Bangla government circulars into English, filters roles with a deterministic scoring engine (zero LLM API cost), and delivers deduplicated HTML digests via Telegram.

---

## Live Output & Production Proof

### Daily Categorized Telegram Digest
<img width="451" height="856" alt="digest-preview" src="https://github.com/user-attachments/assets/c5f4a749-fbd8-4fd7-9487-164cace0d936" />


### Automated Daily CI/CD Runs (GitHub Actions)
<img width="1240" height="407" alt="actions-proof" src="https://github.com/user-attachments/assets/f371f878-a4fa-444a-bccc-55c9e494194f" />


### Production Workflow Repository
<img width="1381" height="516" alt="production-repository" src="https://github.com/user-attachments/assets/1123e713-a4bb-4986-a0c5-d27656201e28" />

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

## Tech Stack
- **Language:** Python 3.12
- **Extraction & Parsing:** `requests`, `BeautifulSoup4`, `ddgs`
- **Translation & Normalization:** `deep-translator`, custom Bangla regex & numeral parser
- **State Persistence:** SQLite (`sqlite3`)
- **CI/CD & Delivery:** GitHub Actions (`cron`, `concurrency` locking, `git pull --rebase`), Telegram Bot API
