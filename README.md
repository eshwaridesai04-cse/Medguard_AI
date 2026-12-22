# MUDGUARD AI
**AI-Based Medical Report Verification, Longitudinal Tracking & Privacy Protection System**

MUDGUARD AI is a full-stack medical report verification, longitudinal health tracking, and privacy-first patient record system with multilingual (English, Kannada, Hindi) report understanding and an educational basic health assistant.

---

## Core Objectives (Preserved Foundation)
1. **AI-Based Medical Report Verification**: Responsible multi-signal checks (duplicate detection, missing info detection, logical/unit consistency, PDF/image modification indicators, statistical plausibility check using Scikit-learn `IsolationForest` on synthetic baselines, and comparison against `TrustedLabRecord` when available). Never labels a report fake merely because a medical value is abnormal.
2. **Longitudinal Patient Health Tracking**: Extracts structured parameters (`Hemoglobin`, `WBC`, `Platelets`, `Fasting Blood Glucose`, `HbA1c`, `Lipid Profile`, `Creatinine`, `ALT`, `AST`, `TSH`, `Vitamin D`) using NLP, stores historical values, computes deltas and trends via Pandas & NumPy, and renders interactive Recharts graphs with reference ranges.
3. **Medical Data Privacy & Protection**:
   - **Argon2id** password hashing (`argon2-cffi`)
   - **AES-256-GCM** per-report envelope encryption (unique 256-bit DEK per report encrypting both the uploaded file blob and extracted OCR text)
   - **JWT + RBAC** (`patient`, `doctor`, `admin`) with strict patient-ownership isolation
   - **Consent-Based Sharing**: Patients grant/revoke scoped, time-limited access to specific doctors
   - **Audit Logs**: Access attempts, uploads, consent changes, and denials are logged without exposing raw medical report contents

## Additional Accessibility Features
- **Multilingual Report Understanding**: Calm, non-alarmist explanations in **English**, **ಕನ್ನಡ (Kannada)**, and **हिन्दी (Hindi)**.
- **Patient-Friendly Guidance**: Explains out-of-range values calmly, avoids false reassurance or diagnosis, and highlights when to consult a qualified physician.
- **Educational Basic Health Assistant & Reminders**: General symptom guidance (`cold`, `fever`, `cough`, `body pain`) with precautions (never automatically prescribing tablets or dosages) and personal follow-up reminders.

---

## Project Structure
```text
Medguard/
├── docker-compose.yml                 # Optional PostgreSQL 16 service
├── README.md
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                    # FastAPI application entrypoint
│   │   ├── core/                      # Config & PostgreSQL/SQLAlchemy setup
│   │   ├── models/                    # User, MedicalReport, ExtractedParameter, ConsentGrant, AuditLog
│   │   ├── schemas/                   # Pydantic request/response schemas
│   │   ├── security/                  # Argon2id, AES-256-GCM envelope encryption, JWT RBAC, Audit
│   │   ├── ocr/                       # OpenCV preprocessing + Tesseract OCR (+ PyMuPDF PDF handling)
│   │   ├── nlp/                       # Medical parameter parser & EN/KN/HI explanations
│   │   ├── verification/              # Responsible multi-signal report verification + IsolationForest
│   │   ├── tracking/                  # Pandas/NumPy longitudinal trend engine
│   │   ├── assistant/                 # Educational EN/KN/HI symptom assistant
│   │   ├── demo/                      # Synthetic demonstration report generator & trusted seeds
│   │   └── api/                       # Modular FastAPI routers
│   └── tests/
│       └── test_end_to_end_workflow.py
└── frontend/
    ├── package.json
    ├── vite.config.ts
    └── src/
        ├── App.tsx
        ├── types.ts
        ├── api/client.ts
        └── components/
            ├── AuthView.tsx
            ├── UploadAndVerifyTab.tsx
            ├── TrendsTab.tsx
            ├── PrivacyTab.tsx
            └── AssistantTab.tsx
```

---

## Prerequisites & Installation

### 1. System Tools
- **Python 3.12+** (recommended; verified on Python 3.12.10)
- **Node.js 20+** and **npm**
- **PostgreSQL 15+** (or Docker with `docker compose up -d postgres`). If PostgreSQL is unavailable during local development and `ALLOW_SQLITE_FALLBACK=true`, the backend falls back to a local SQLite dev database (`backend/data/medguard.db`) and displays the active backend in `/api/health`.
- **Tesseract OCR** (`tesseract.exe` on Windows):
  - Required for extracting text from **JPG/PNG** image scans.
  - Install from UB Mannheim Tesseract Windows builds or package manager and ensure `tesseract` is on `PATH` (or set `TESSERACT_CMD` in `backend/.env`).
  - Note: If `tesseract.exe` is not installed, digital PDF reports with embedded text still process through OpenCV quality inspection + PyMuPDF text extraction with an explicit warning; raster JPG/PNG reports require Tesseract OCR.

### 2. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Edit .env with your PostgreSQL credentials and strong JWT_SECRET_KEY
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

---

## Running Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
And for the frontend TypeScript check & production build:
```powershell
cd frontend
npm run build
```

---

## Synthetic Demonstration Disclaimer
All built-in sample reports generated in `backend/synthetic_reports/` are **synthetic demonstration documents** labeled `SYNTHETIC SAMPLE REPORT` and do not represent real patients. The `IsolationForest` plausibility check is fitted on synthetic normalized reference intervals solely to flag extreme OCR/unit outliers for human review—never as a clinical diagnosis or fraud verdict.
