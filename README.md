# BinSight — AI Waste Sorting, Contamination Triage & Municipal Diversion Analytics

**Every fourth item Americans drop into a recycling bin doesn't belong there — ruining clean paper and plastic bales, costing cities $125–$175 per ton in contamination fees, and sparking preventable recycling-facility fires.**

BinSight gives residents instant, city-specific bin decisions with step-by-step prep instructions — and gives municipal sustainability teams a live, exportable contamination & diversion audit ledger.

- **Live Interactive App:** https://binsight.gilbertcv.com
- **Demo Video (1080p HD):** https://youtu.be/8idUG1p38ls

![BinSight Modern Sorting Station](docs/images/01-cover.jpg)

### Visual Overview

| Split-Stream Sorting Station | Municipal Optical Recovery | 3-Stream Triage Architecture |
| :---: | :---: | :---: |
| ![BinSight Sorting Station](docs/images/01-cover.jpg) | ![BinSight Municipal Facility](docs/images/02-workflow.jpg) | ![BinSight Architecture Diorama](docs/images/03-architecture.jpg) |

---

## How It Works in 30 Seconds

| Step | What You Do | What BinSight Delivers |
| --- | --- | --- |
| **1. Pick Your City or ZIP** | Choose **Seattle, San Francisco, Austin, NYC**, or configure a **Custom ZIP Rulebook** (compost, PLA bioplastics, soiled paper, glass, MRF fine $/ton). | Loads the exact local MRF and municipal acceptance overrides for your curb. |
| **2. Snap, Type, or Tap an Item** | Upload a photo, describe an ambiguous item, or tap one of 10 real-world wish-cycling traps (greasy pizza box, #7 PLA cup, lithium battery, chip bag, HDPE #2 jug, dirty yogurt tub). | Identifies the material, resin code, condition flags, and local rule overrides in milliseconds. |
| **3. Follow Prep & Track Impact** | Follow the color-coded bin split (e.g., *tear off clean lid → Recycle, greasy bottom → Compost*), view contamination risk (0–100), and inspect the audit trace. | Logs diverted weight (lbs), avoided MRF contamination fines ($), and CO2e saved (kg) to an exportable CSV/JSON municipal dashboard. |

---

## Why Not Just Read the Bin Sticker or Use Ctrl+F?

| Capability | Static Bin Sticker / PDF / Ctrl+F | **BinSight** |
| --- | --- | --- |
| **City-to-city rule overrides** | Generic rules miss critical local differences (e.g., #7 PLA cups are Compost in Seattle/SF but Trash in Austin/NYC). | **Dynamic municipal rulebooks** + custom ZIP overrides applied on every triage. |
| **Multi-part & soiled items** | Says "Cardboard: Yes" — causing residents to toss grease-soaked pizza boxes and ruin entire paper bales. | **Part-by-part split guidance** (*clean lid → Recycle, greasy bottom → Compost/Trash*) with hover-linked prep steps. |
| **Contamination risk & safety** | No warning about thermal-runaway fires from lithium batteries or MRF tanglers from plastic film. | **0–100 Contamination Risk Gauge**, Critical HazMat blocks, and plain-English MRF mechanical explanations. |
| **Municipal ROI & audit trail** | Zero visibility into what residents get wrong most often. | **Live Facility Diversion Dashboard** with top confusion hotspots, avoided MRF fines ($/ton), EPA WARM CO2e math, and CSV/JSON audit exports. |

---

## What Happens If Something Goes Wrong?

| Failure Mode | How BinSight Handles It |
| --- | --- |
| **Unrecognized or mixed-material item** | Applies the **EPA Anti-Wish-Cycling Safeguard (`FALLBACK-NO-WISHCYCLE`)**, routing uncertain items to Trash so clean recycling bales are never spoiled. |
| **No curbside compost in user's ZIP** | Automatically re-routes food-soiled paper and compostable cups to Trash while still salvaging clean recyclable parts (e.g., clean pizza box lid). |
| **Unknown municipality ID or ZIP** | Auto-matches known 3-digit ZIP prefixes (e.g., `10001` → NYC DSNY), falls back to a safe custom ZIP rulebook, or returns a clear HTTP `400` with actionable feedback. |
| **Empty or oversized photo upload** | Rejects empty uploads (`400`) and files over 10 MB (`413`) cleanly without crashing the worker. |
| **Offline / zero external API keys** | Runs 100% locally via the deterministic hybrid rule engine with sub-millisecond latency and full rule-engine provenance in the `•••` Inspector Drawer. |

---

## Architecture

```text
+-------------------------------------------------------------------+
|                 Mobile-First Calm Executive SPA                   |
|  Desktop (1440x900) · Mobile (390x844) · Dual-Pane Fold (884px)   |
|  [1. City/ZIP] -> [2. Photo/Text/Presets] -> [3. Decision + Prep] |
|  [••• Inspector Drawer: Rule Trace]  [Facility Analytics Tab]     |
+---------------------------------+---------------------------------+
                                  | REST / Multipart JSON & CSV
                                  v
+-------------------------------------------------------------------+
|                     FastAPI Service (Port 8000)                   |
|  /health · /api/municipalities · /api/presets · /api/triage       |
|  /api/triage/image · /api/analytics · /api/analytics/export.{csv,json}
+----------------+----------------------------------+---------------+
                 |                                  |
                 v                                  v
+---------------------------------+  +------------------------------+
|  Hybrid Waste Triage Engine     |  | Facility Diversion Ledger    |
|  - Material & Resin Classifier  |  | - Diverted vs. Landfill lbs  |
|  - Condition Modifiers          |  | - Avoided MRF Fines ($/ton)  |
|  - Municipal Override Rulebooks |  | - EPA WARM CO2e Factors      |
|  - Audit Trace & Risk Scorer    |  | - Top Confusion Hotspots     |
+---------------------------------+  +------------------------------+
```

---

## Judge Verification Guide (Under 2 Minutes)

1. **Start BinSight** (Docker or local Python — see Quickstart below) and open `http://localhost:8000/`.
2. **Verify Split-Stream Contamination Prevention (15s):**
   - With **Seattle, WA** selected, tap **Greasy Pizza Box**.
   - Confirm the decision is **Split Stream**, Risk Score **78 (HIGH)**, and hover over **Clean Top Lid** / **Greasy Bottom Half** to see the matching Prep Steps highlight simultaneously.
3. **Verify Real-World Municipal Rule Overrides (20s):**
   - Tap **Compostable PLA Cup** under **Seattle, WA** → confirm **Compost (Green Bin)**.
   - Click **Austin, TX** (or **New York City, NY**) → watch the exact same cup flip instantly to **Trash / Landfill** because Austin and NYC composting facilities reject #7 PLA bioplastics.
4. **Verify Critical HazMat Triage & Rule Audit Inspector (20s):**
   - Tap **Lithium-Ion Battery** → confirm **HazMat Drop-Off Only** with **95+ CRITICAL** risk and terminal-taping instructions.
   - Click **`•••`** (top right) or **Rule-Engine Audit Trace →** to inspect the exact fired rule IDs (`HAZMAT-LI-ION-CRITICAL`), agency source, resin code, and latency.
5. **Verify Facility Diversion Dashboard & Audit Exports (25s):**
   - Switch to **Facility Analytics** → inspect live **Diverted Weight**, **Avoided MRF Fines ($)**, **CO2e Saved**, and **Top Resident Confusion Items**.
   - Click **Export CSV** and **Export JSON** to download the RFC 4180 audit CSV and structured JSON report.

---

## Quickstart

### Run Locally (Python 3.11+)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Run with Docker

```bash
docker build -t binsight:latest .
docker run -p 8000:8000 binsight:latest
```

Verify health:

```bash
curl http://localhost:8000/health
```

### Run Automated Tests

```bash
pytest -v
```

---

## License

MIT License — see [LICENSE](LICENSE).
