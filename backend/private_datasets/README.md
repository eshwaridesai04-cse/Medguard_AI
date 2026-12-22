# MedGuard AI — Private ML Datasets Directory (Backend Only)

Place only **authorized, de-identified CSV datasets** in this directory for local backend ML training.

## Rules
- Never place real identifiable patient records (names, emails, phone numbers, MRNs, Aadhaar) in CSV files here.
- Never place synthetic/demo CSVs here to claim clinical validation.
- Accompany every dataset with a `manifest.json` containing:
  ```json
  {
    "dataset_version": "v1.0.0",
    "source": "Authorized dataset source name",
    "license": "Exact license (e.g. CC-BY-4.0 / Apache-2.0 / Institutional)",
    "data_file": "dataset.csv",
    "synthetic_clinical_claim": false
  }
  ```

## Usage (from `backend/` directory)
```powershell
# Inspect all CSV datasets & check training eligibility
.\.venv\Scripts\python.exe scripts\train_ml.py --inspect

# Train a validated classifier (never auto-activates unvalidated models)
.\.venv\Scripts\python.exe scripts\train_ml.py --train --dataset dataset.csv --target label_col --task classification --algorithm random_forest --group-col patient_id
```

Datasets are never exposed through public frontend URLs.
