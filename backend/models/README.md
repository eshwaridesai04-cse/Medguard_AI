# MedGuard AI — Backend Model Artifacts

- `hcv_classification_model.joblib` is a standalone classifier for the HCV dataset's `Category` target. It is not loaded by the application runtime. Its companion `hcv_training_metadata.json` records features and evaluation metrics but does not record dataset source, license, or a dataset hash, so its provenance is incomplete.
- Additional artifacts created by `backend/scripts/train_ml.py` include versioned `.meta.json` provenance/evaluation records and are marked `status: "experimental"` and `is_active: false`.
- Model artifacts are never exposed through public frontend routes. Experimental models are not automatically activated.
