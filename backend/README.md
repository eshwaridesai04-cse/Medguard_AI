# MedGuard AI — Backend (Phases 1–10: PostgreSQL, RLS, Auth, Upload, OCR, Verification, Tracking, Explanations, Privacy & Health Assistant)

**MedGuard AI** is an academic engineering prototype for an AI-powered medical report verification, longitudinal health tracking, and privacy protection system.

> **Important Disclaimer:** This project is an academic prototype, **not** a certified medical diagnostic or document-authentication product.

---

## 1. Security & Database Architecture

- **Framework**: FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic + PostgreSQL (`psycopg` 3).
- **Least-Privilege PostgreSQL Access**:
  - Runtime application connects via `DATABASE_URL` using the dedicated **`medguard_app`** role (`LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, **`NOBYPASSRLS`**) with minimal table DML grants (`SELECT, INSERT, UPDATE, DELETE` on application tables and `SELECT` on `alembic_version`).
  - Schema migrations run strictly via a separate privileged **`MIGRATION_DATABASE_URL`** (`postgres` or schema owner).
- **PostgreSQL Row-Level Security (RLS)**:
  - Enabled with `FORCE ROW LEVEL SECURITY` on `patient_profiles`, `reports`, `report_extractions`, `report_explanations`, `health_conversations`, `health_messages`, `measurements`, `verification_results`, `verification_evidence`, `document_fingerprints`, `consent_records`, `family_access`, `reminders`, and `audit_logs`.
  - Authenticated requests bind `app.current_user_id` **transaction-locally** (`set_config('app.current_user_id', :uid, true)`), and SQLAlchemy pool `checkout`/`checkin` listeners reset the setting so pooled connections never leak identity across requests.
  - `reports` and `measurements` allow full ownership operations for the owning patient and **read-only (`SELECT`)** access for an authorized family member only when `consent_records` is active (`revoked_at IS NULL`, `expires_at IS NULL OR expires_at > now()`), `family_access.access_status = 'active'`, `access_scope` grants the requested resource (`read_reports`, `read_measurements`, or `full`), and `target_report_id` (if set) matches.
  - Self-grants are blocked in both API validation and PostgreSQL `WITH CHECK` RLS policies.
  - `audit_logs` is append-only (`INSERT`) and owner-readable (`SELECT`) without storing passwords, JWTs, encryption keys, or medical report contents.
- **Authentication**:
  - **Argon2id** password hashing (`argon2-cffi`).
  - Signed **JWT** (`PyJWT`) with `jti` backed by PostgreSQL `auth_sessions` so `POST /api/auth/logout` enforces server-side revocation.
  - Brute-force login throttling via `login_attempts`.
- **Report Encryption at Rest (AES-256-GCM)**:
  - `REPORT_ENCRYPTION_KEY` (32-byte / 256-bit base64 or hex key) is read strictly from environment variables (`backend/.env`) — **never hardcoded, never stored in PostgreSQL, and never returned in API responses or logs**.
  - Every upload generates a fresh 96-bit (`12`-byte) random nonce (`os.urandom(12)`), binds `(report_id, patient_id, file_checksum)` as Additional Authenticated Data (AAD), stores `ciphertext || 16-byte GCM authentication tag` under an opaque random UUID key (`<uuid>.enc`) inside `PRIVATE_STORAGE_DIR` (outside `frontend/` and ignored by Git), and verifies both GCM tag and SHA-256 checksum on decryption.

### Key-Management Strategy (Local Academic Prototype)
1. **Master Key Source**: A single 256-bit symmetric `REPORT_ENCRYPTION_KEY` is generated offline using `secrets.token_bytes(32)` and stored exclusively in `backend/.env` (git-ignored).
2. **Database Separation**: Encryption keys are **never** stored in PostgreSQL (`reports` stores only algorithm, random 96-bit nonce, and GCM auth tag metadata, while the ciphertext + tag file resides in `PRIVATE_STORAGE_DIR`).
3. **Backup & Recovery**: Back up `backend/.env` (specifically `REPORT_ENCRYPTION_KEY`) in a separate secure password manager/offline vault from PostgreSQL backups. Losing `REPORT_ENCRYPTION_KEY` makes stored encrypted files unrecoverable.
4. **Production Path**: For production deployment beyond an academic prototype, replace the `.env` key with a cloud KMS / HSM envelope key-wrapping flow (`DEK` per report wrapped by a KMS `KEK`) to enable zero-downtime key rotation.

---

## 2. Environment Configuration (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` (never commit `.env`):

```env
APP_NAME=MedGuard AI Backend
APP_ENV=development
DEBUG=false

# Least-privilege runtime PostgreSQL URL (medguard_app, NOBYPASSRLS)
DATABASE_URL=postgresql+psycopg://medguard_app:<app_password>@localhost:5432/medguard_db

# Privileged Alembic migration URL (kept separate from runtime credentials)
MIGRATION_DATABASE_URL=postgresql+psycopg://postgres:<postgres_password>@localhost:5432/medguard_db

# Strong JWT signing secret & 32-byte AES-256-GCM key (generate with Python secrets)
SECRET_KEY=<strong-random-secret>
REPORT_ENCRYPTION_KEY=<urlsafe-base64-32-byte-key>
PRIVATE_STORAGE_DIR=private_storage
PRIVATE_MODEL_DIR=private_models
PRIVATE_DATASET_DIR=private_datasets
SIMILAR_DOCUMENT_THRESHOLD=0.88
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

Generate a 32-byte AES-256-GCM key locally:
```powershell
backend\.venv\Scripts\python.exe -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

---

## 3. Database Migrations (Alembic)

Migrations apply via `MIGRATION_DATABASE_URL`:
- `0001_medguard_phase2_schema` — Core 11-table UUID schema & base RLS
- `0002_phase3_auth_sessions` — `users.role`, `patient_profiles.full_name`, `auth_sessions`, `login_attempts`
- `0003_phase4_rls_and_reports` — `reports` encryption metadata (`encryption_algorithm`, `encryption_nonce`, `encryption_tag`, `verification_status`), `consent_records.target_report_id`, consent-scoped & `audit_logs` RLS policies
- `0004_phase5_ocr_extraction` — `report_extractions` encrypted text metadata (`extracted_text_nonce`, `extracted_text_tag`, `extracted_text_checksum`, `page_count`, `average_confidence`, `error_message`), `measurements` confirmation fields (`reference_range_text`, `page_number`, `needs_manual_confirmation`, `confirmation_notes`), and consent-scoped `report_extractions` RLS policies
- `0005_phase6_verification_ml` — Adds `verification_rule_versions`, `document_fingerprints` (with `FORCE ROW LEVEL SECURITY`), `model_registry`, and `model_evaluations`; extends `verification_results` (`rule_version_id`, `confidence`, `manual_review_*`) and `verification_evidence` (`check_id`, `severity`, `recommended_action`) with consent-scoped SELECT RLS policies
- `0006_phase8_explanations` — Adds `report_explanations` metadata table (`report_id`, `patient_id`, `language`, `explanation_version`, `knowledge_base_version`, `source_measurement_ids_json`, `generated_at`) with `FORCE ROW LEVEL SECURITY`, consent-scoped SELECT (`read_reports`/`full`), and `medguard_app` DML grants without duplicating sensitive medical contents
- `0007_phase9_privacy_consent` — Adds `consent_records.permitted_actions` (`read`-only default) and `relationship_label`, and extends `audit_logs` RLS (`audit_logs_select_resource_owner`) so owning patients can audit authorized and denied access attempts targeting their reports, measurements, and consents
- `0008_phase10_health_assistant` — Adds `health_conversations` and `health_messages` (with AES-256-GCM encrypted message payloads stored in `PRIVATE_STORAGE_DIR` and `FORCE ROW LEVEL SECURITY` owner policies)

Run from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic history
```

---

## 4. Implemented API Endpoints

### Health & Diagnostics
- `GET /` — Service welcome status
- `GET /health` — App & DB health (`200` healthy/degraded, `503` unavailable)
- `GET /api/db/health` — Developer DB diagnostics (`connection_status`, `dialect`, `database_name`, `runtime_role`, `bypass_rls`, `migration_version`, `table_count`, `tables`)

### Authentication & Patient Profile (JWT + Argon2id)
- `POST /api/auth/register` — Register patient + create `PatientProfile`
- `POST /api/auth/login` — Authenticate with throttling & non-enumerating `401`
- `GET /api/auth/me` & `PUT /api/auth/me` — Read/update own profile
- `POST /api/auth/logout` — Revoke active JWT session in PostgreSQL
- `POST /api/patient/profile`, `GET /api/patient/profile`, `GET /api/patient/reports`, `GET /api/patient/measurements`, `GET /api/patient/health-history`

### Encrypted Medical Reports (`POST/GET/DELETE`)
- `POST /api/reports/upload` — Multipart upload (`PDF`, `JPG`, `JPEG`, `PNG`; max `10 MB`). Validates extension, declared MIME, magic-byte signature, path-traversal safety, and structural integrity (`pypdf`/`Pillow`); encrypts with AES-256-GCM; stores in `PRIVATE_STORAGE_DIR`.
- `GET /api/reports/` — Returns `{"reports": [...], "shared_reports": [...]}` for the authenticated user.
- `GET /api/reports/{report_id}` — Safe report metadata (owner or active consent with `read_reports`/`full`).
- `GET /api/reports/{report_id}/download` — Decrypts & verifies integrity before streaming file bytes (owner or active consent).
- `DELETE /api/reports/{report_id}` — Owner-only soft deletion + encrypted blob purge (`403` for non-owners including consented family members).

### Consent & Family Access
- `POST /api/consents/` — Grant scoped (`read_reports`, `read_measurements`, `full`), optional report-specific (`target_report_id`), time-bound consent (blocks self-grants).
- `GET /api/consents/` — List consents granted by or shared with current user.
- `POST /api/consents/{consent_id}/revoke` — Immediately revokes consent and disables `family_access`.

### OCR & Medical Data Extraction (Phase 5)
- `POST /api/reports/{report_id}/process` — Decrypts the encrypted report into a protected temporary directory, runs the PDF/OpenCV/Tesseract OCR pipeline, deletes temporary files immediately in `finally:`, extracts structured measurements, encrypts per-page OCR text in `PRIVATE_STORAGE_DIR`, and saves `ReportExtraction` + `Measurement` rows under RLS.
- `GET /api/reports/{report_id}/extraction` — Decrypts OCR page text and extraction metadata for the owning patient or a user with active `read_reports`/`full` consent.
- `GET /api/reports/{report_id}/measurements` — Returns extracted measurements for the owning patient or a user with active `read_measurements`/`read_reports`/`full` consent.
- `POST /api/reports/{report_id}/confirm-extractions` — Allows the owning patient to confirm or correct uncertain extracted values/units/ranges (`needs_manual_confirmation` -> `patient_confirmed=True`).

### Report Verification & ML Registry (Phase 6)
- `POST /api/reports/{report_id}/verify` — Owner-only. Executes data normalization (`app/ai/data_validation.py`), patient-scoped SHA-256 + resolution-invariant perceptual hash (`dHash`) duplicate checks (`app/ai/duplicate_detection.py`), modular consistency rules (`CONSISTENCY-001`..`010`), cautious PDF/image integrity checks (`INTEGRITY-001`..`005`), optional authoritative trusted-source checksum verification, and advisory ML inference (only when active trained models exist). Persists `VerificationResult`, `VerificationEvidence`, and `DocumentFingerprint`.
- `GET /api/reports/{report_id}/verification` — Retrieve verification status (`NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS`, `POSSIBLE_INCONSISTENCY`, `DUPLICATE_DETECTED`, `NEEDS_MANUAL_REVIEW`, `VERIFIED_AGAINST_TRUSTED_SOURCE`), explanation, and manual review state for the owning patient or a user with active `read_reports`/`full` consent.
- `GET /api/reports/{report_id}/verification/evidence` — Detailed per-check evidence trail for owner or consented reader.
- `POST /api/reports/{report_id}/verification/manual-review` — Owner-only manual confirmation or issue flagging (`confirmed_valid`, `flagged_issue`, `needs_reupload`) with review notes.
- `GET /api/models/status` — Honest ML model training status, runtime availability, and dataset provenance report without exposing patient records.
- `GET /api/models/evaluation` — Recorded ML evaluation metrics (`Accuracy`, `Precision`, `Recall`, `F1`, `Confusion Matrix`, `ROC-AUC`, `FPR`) from `model_evaluations`.

### Longitudinal Patient Health Tracking (Phase 7)
- `GET /api/patients/me/health-history` — Full chronological, unit-normalized longitudinal measurements across tracked parameters, excluding unconfirmed or low-confidence OCR values from finalized trends until manually confirmed. Supports `start_date`, `end_date`, `parameters`, `include_unconfirmed`, and optional consent-checked `patient_id`.
- `GET /api/patients/me/health-history/{parameter}` — Detailed chronological series, deltas (`previous_value`, `latest_confirmed_value`, `absolute_change`, `percentage_change`, `direction`), and non-diagnostic change alerts for a single parameter (aliases such as `hb`, `Blood glucose`, `Platelet count` map to canonical names).
- `GET /api/patients/me/health-summary` — Latest vs previous snapshots, out-of-range counts against laboratory-supplied reference ranges, and calm follow-up notices.
- `GET /api/patients/me/health-trends` — Recharts-ready `chart_points` (`date`, `timestamp`, `value`, `unit`, `reference_min`, `reference_max`, `is_outside_reference_range`, `report_id`, `patient_confirmed`) and trend metrics.

### Multilingual Medical Report Explanations & Terminology KB (Phase 8)
- `POST /api/reports/{report_id}/explanation` — Owner-only. Generates patient-friendly educational explanation in English (`en`), Kannada (`kn`), or Hindi (`hi`) grounded in actual extracted/confirmed measurements, lab reference ranges, verification findings, and confirmed longitudinal trends, while recording non-sensitive provenance in `report_explanations`.
- `GET /api/reports/{report_id}/explanation?language=en|kn|hi` — Retrieves multilingual structured explanation for the owning patient or a user with active `read_reports`/`full` consent.
- `GET /api/medical-knowledge/parameters?language=en|kn|hi` — Lists curated educational medical terminology from `app/data/medical_knowledge_base.json` (`kb-v1.0.0`) with documented sources.
- `GET /api/medical-knowledge/parameters/{parameter}?language=en|kn|hi` — Retrieves localized terminology and precautions for a standard name or alias (e.g. `hb`, `Blood glucose`, `creatinine`).

### Privacy Dashboard, Consent & Data Management (Phase 9)
- `GET /api/privacy/dashboard` — Live PostgreSQL summary (zero hardcoded stats) covering AES-256-GCM encryption counts, `medguard_app` (`NOBYPASSRLS`) verification, storage/measurement counts, active/inactive consents, audit metrics, and retention/deletion policy.
- `GET /api/privacy/access-history` — Chronological audit log events visible under PostgreSQL RLS (`actor_relationship`: `self`, `authorized_family`, `external_or_unauthorized`).
- `GET /api/privacy/active-consents` — Strictly active (non-revoked, non-expired) consents granted by or shared with the user.
- `GET /api/privacy/security-events` — Security events (registrations, logins, logouts, consent changes, deletions, and all denied access attempts).
- `POST /api/privacy/consents`, `GET /api/privacy/consents`, `GET /api/privacy/consents/{consent_id}`, `POST /api/privacy/consents/{consent_id}/revoke` — Scoped, read-only, time-bound, revocable consent management with self-grant prevention and future expiry validation.
- `GET /api/privacy/reports`, `GET /api/privacy/measurements`, `DELETE /api/privacy/reports/{report_id}` — Patient-controlled report & measurement listing and safe soft deletion + encrypted blob purge while retaining security audit logs.

### AI-Based Basic Health Assistant (Phase 10)
- `POST /api/health-assistant/chat` — Educational, non-diagnostic Q&A in English (`en`), Kannada (`kn`), and Hindi (`hi`) backed by `app/data/health_assistant_kb.json` (`ha-kb-v1.0.0`). Features deterministic emergency screening (advising immediate care / calling `112` in India), prescription/dosage refusal, general medicine education, opt-in confirmed patient history context (never unconfirmed OCR values), and AES-256-GCM encrypted conversation persistence.
- `GET /api/health-assistant/conversations` — Lists authenticated patient's active conversations.
- `GET /api/health-assistant/conversations/{conversation_id}` — Decrypts and retrieves owned conversation history (blocks cross-patient access under RLS).
- `DELETE /api/health-assistant/conversations/{conversation_id}` — Soft-deletes owned conversation and purges encrypted `.enc` message blobs.

---

## 5. OCR Architecture, Tesseract Setup & Known Limitations

### OCR & PDF Processing Workflow
1. **Temporary Decryption**: `process_owned_report_ocr()` verifies ownership, decrypts the AES-256-GCM file into an isolated `PRIVATE_STORAGE_DIR/_tmp_ocr/ocr_*` temporary directory, processes pages, and removes temporary files immediately in a `finally:` block. Extracted text is never logged.
2. **PDF Handling (`PyMuPDF`)**: Iterates page-by-page. Pages with an embedded printed text layer (`>= 25` chars) extract text directly (`pdf_embedded_text`). Pages without sufficient embedded text are rendered at `220 DPI` into raster images and routed through OpenCV + Tesseract (`pdf_scanned_ocr`).
3. **Image Preprocessing (`OpenCV`)**: JPG/JPEG/PNG uploads and scanned PDF pages are upscaled if below `1400 px`, converted to grayscale, denoised (`fastNlMeansDenoising`), deskewed (`minAreaRect` when tilt `>= 0.4°`), contrast-enhanced (`CLAHE`), and binarized (`adaptiveThreshold`), recording blur variance and contrast metrics.
4. **Tesseract OCR (`pytesseract`)**: Runs `--oem 3 --psm 6`, computes mean word confidence, and marks low-confidence pages/values for manual confirmation.
5. **Parameter Extraction (`app/ai/parameter_extractor.py`)**: Uses regular expressions + Pandas/NumPy ordering to extract `Hemoglobin`, `WBC`, `RBC`, `Platelets`, `Fasting Blood Glucose`, `HbA1c`, `Serum Creatinine`, `Total Cholesterol`, `LDL Cholesterol`, `HDL Cholesterol`, `Triglycerides`, `Vitamin D`, `TSH`, `ALT (SGPT)`, and `AST (SGOT)` along with printed units, printed reference ranges (never assuming universal ranges), test date, page number, and original line text. Uncertain values/units or low-confidence OCR outputs are flagged `needs_manual_confirmation=True` rather than guessed.

### Tesseract OCR Installation on Windows
1. Download the official Windows installer from the UB Mannheim Tesseract repository (`tesseract-ocr-w64-setup-*.exe`).
2. Install to `C:\Program Files\Tesseract-OCR\`.
3. Either add `C:\Program Files\Tesseract-OCR` to your Windows `PATH`, or set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `backend/.env`.
4. Verify in PowerShell: `tesseract --version`.

### Known Phase 5 Limitations
- **Host Tesseract Dependency**: Digital/printed PDFs extract directly via PyMuPDF even without `tesseract.exe`, whereas raster JPG/PNG images and scanned image-only PDFs return `503 Service Unavailable` unless `tesseract.exe` is installed on the host.
- **Line-oriented Regex Extraction**: Multi-column or complex table layouts where test names and values span unrelated lines may require patient review via `POST /api/reports/{report_id}/confirm-extractions`.

---

## 6. Report Verification Algorithms & Machine Learning Policy (Phase 6)

### Responsible Verification Design
- Automated checks **never classify a report as fake/forged solely because a clinical value is abnormal** or because lab formatting differs across laboratories.
- Allowed verification statuses are strictly:
  - `NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS`
  - `POSSIBLE_INCONSISTENCY`
  - `DUPLICATE_DETECTED`
  - `NEEDS_MANUAL_REVIEW`
  - `VERIFIED_AGAINST_TRUSTED_SOURCE`
- Exact duplicates (`SHA-256`) and perceptual hash similarities (`dHash`) are queried strictly within the authenticated patient's own `document_fingerprints` under PostgreSQL RLS; another patient's files are never matched or exposed.

### Dataset Provenance & Current ML Training Status
- **Model A**: `TF-IDF` + `LogisticRegression` document type classifier (`CBC`, `Lipid profile`, `Thyroid profile`, `Glucose report`, `Kidney function test`, `Liver function test`). Uses source/patient-isolated `GroupShuffleSplit`.
- **Model B**: Experimental `IsolationForest` anomaly detector using strictly non-PII structured features (`measurement_count`, `missing_unit_ratio`, `missing_ref_range_ratio`, `invalid_date_count`, `duplicate_parameter_count`, `mean_ocr_confidence`, `min_ocr_confidence`).
- **Privacy & Provenance Policy**: Training on uploaded patient reports automatically is disabled. Training executes only when a curated, legally licensed dataset with a valid `PRIVATE_DATASET_DIR/manifest.json` (`source`, `license`, `synthetic_clinical_claim=false`) is supplied.
- **Current Environment Status**: Both models are honestly marked **`blocked` / not trained** because:
  1. No legally usable, labelled medical report dataset exists in `PRIVATE_DATASET_DIR`.
  2. Local Windows Application Control policy blocks loading compiled Cython `.pyd` extensions inside `scikit-learn` (`ImportError: DLL load failed while importing murmurhash`).
  Verification runs deterministically via Parts 1–4 and does not fabricate ML predictions.

---

## 7. Longitudinal Patient Health Tracking & Alert Rules (Phase 7)

- **Confirmation Gate**: Finalized longitudinal trends (`data_points`, deltas, `chart_points`, and alerts) include only verified patient-confirmed measurements (`patient_confirmed=True`, `needs_manual_confirmation=False`). Unconfirmed or low-confidence OCR readings remain excluded until confirmed via `POST /api/reports/{report_id}/confirm-extractions`.
- **Unit Normalization & Compatibility**: Verified conversions (e.g., `mmol/L` Glucose → `mg/dL`, `umol/L` Creatinine → `mg/dL`, `lakh/cumm` Platelets → `10^3/uL`) normalize compatible measurements while preserving `original_value`, `original_unit`, and `original_reference_min`/`original_reference_max`. Incompatible units are never compared numerically (`comparable=False`).
- **Non-Diagnostic Alerts**: Configurable rules (`TREND_SIGNIFICANT_PCT_CHANGE=15.0`, `TREND_CONSECUTIVE_ALERT_COUNT=2`) emit calm informational notices when confirmed readings fall outside supplied lab reference ranges, change significantly between readings, or repeat out-of-range across reports—always without diagnosing diseases or recommending medication dosages.
- **Privacy & Consent Enforcement**: Strictly protected by JWT authentication, PostgreSQL RLS (`measurements_owner_select`, `measurements_consent_select`), and active non-revoked/non-expired `read_measurements` or `full` sharing consent.

---

## 8. Multilingual Explanation Engine & Translation Architecture (Phase 8)

- **Curated Medical Knowledge Base (`app/data/medical_knowledge_base.json`)**: Stored separately from application logic (`kb-v1.0.0`), sourced from MedlinePlus (U.S. NLM), WHO patient education diagnostics, and National Health Portal India, covering English (`en`), Kannada (`kn`), and Hindi (`hi`) alongside English parameter names to prevent ambiguity.
- **Modular Translation Layer (`app/services/translation_service.py`)**: Prioritizes curated medical terminology and reviewed localized templates across all 3 languages (`en`, `kn`, `hi`) so values, units, dates, and laboratory ranges remain exact. Dynamic uncatalogued terms route through `TranslationProvider`, strictly gated behind `ALLOW_EXTERNAL_TRANSLATION=true` with credentials from `.env`. When unavailable, an explicit localized notice is returned (`translation_fallback_used=True`) rather than silently disguising English text as Kannada or Hindi.
- **Medical Safety Guardrails**: Rejects disease diagnoses, prescriptions/dosages, and false normality claims; excludes low-confidence/unconfirmed OCR items from clinical interpretation; emits calm urgent-care notices if confirmed readings exceed critical safety thresholds.

---

## 9. Running Server & Automated Tests

- **Start FastAPI Server**:
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
  ```
  Swagger UI: `http://127.0.0.1:8000/docs`

- **Run Complete Pytest Suite** (isolated temporary test DBs + isolated temporary PostgreSQL RLS test DB; never modifies `medguard_db`):
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m pytest -v
  ```
