import os
import glob
import json
import joblib
import pandas as pd

from sklearn.model_selection import train_test_split
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score
)

# ------------------------------------------------
# 1. Locate dataset
# ------------------------------------------------

DATA_DIR = "private_datasets"
MODEL_DIR = "models"

os.makedirs(MODEL_DIR, exist_ok=True)

csv_files = glob.glob(os.path.join(DATA_DIR, "*.csv"))

if len(csv_files) != 1:
    raise RuntimeError(
        f"Expected exactly one CSV in {DATA_DIR}, found: {csv_files}"
    )

csv_path = csv_files[0]

print("\nLoading dataset:", csv_path)

df = pd.read_csv(csv_path)

print("Dataset shape:", df.shape)

# ------------------------------------------------
# 2. Validate dataset
# ------------------------------------------------

if "Category" not in df.columns:
    raise ValueError("Target column 'Category' not found.")

df = df.drop(columns=["Unnamed: 0"], errors="ignore")
df = df.dropna(subset=["Category"])

print("\nTarget distribution:")
print(df["Category"].value_counts())

X = df.drop(columns=["Category"])
y = df["Category"].astype(str)

# Remove rows with invalid feature values
# Missing numerical/categorical values are imputed in pipeline.

numeric_features = X.select_dtypes(include=["number"]).columns.tolist()
categorical_features = X.select_dtypes(exclude=["number"]).columns.tolist()

if not numeric_features and not categorical_features:
    raise ValueError("No usable input features found.")

if y.value_counts().min() < 2:
    raise ValueError(
        "At least one target class has fewer than 2 records. "
        "Stratified training is not reliable."
    )

# ------------------------------------------------
# 3. Preprocessing
# ------------------------------------------------

numeric_pipeline = Pipeline([
    ("imputer", SimpleImputer(strategy="median")),
    ("scaler", StandardScaler())
])

categorical_pipeline = Pipeline([
    ("imputer", SimpleImputer(strategy="most_frequent")),
    ("encoder", OneHotEncoder(handle_unknown="ignore"))
])

preprocessor = ColumnTransformer([
    ("numeric", numeric_pipeline, numeric_features),
    ("categorical", categorical_pipeline, categorical_features)
])

# ------------------------------------------------
# 4. Split dataset
# ------------------------------------------------

X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.20,
    random_state=42,
    stratify=y
)

print("\nTraining records:", len(X_train))
print("Testing records:", len(X_test))

# ------------------------------------------------
# 5. Define algorithms
# ------------------------------------------------

algorithms = {
    "LogisticRegression": LogisticRegression(
        max_iter=3000,
        class_weight="balanced"
    ),

    "RandomForest": RandomForestClassifier(
        n_estimators=200,
        class_weight="balanced",
        random_state=42
    )
}

results = {}
trained_models = {}

# ------------------------------------------------
# 6. Train and evaluate
# ------------------------------------------------

for name, algorithm in algorithms.items():

    print(f"\nTraining {name}...")

    pipeline = Pipeline([
        ("preprocessing", preprocessor),
        ("classifier", algorithm)
    ])

    pipeline.fit(X_train, y_train)

    predictions = pipeline.predict(X_test)

    accuracy = accuracy_score(y_test, predictions)
    macro_f1 = f1_score(
        y_test,
        predictions,
        average="macro",
        zero_division=0
    )

    balanced_acc = balanced_accuracy_score(
        y_test,
        predictions
    )

    results[name] = {
        "accuracy": float(accuracy),
        "macro_f1": float(macro_f1),
        "balanced_accuracy": float(balanced_acc)
    }

    trained_models[name] = pipeline

    print("\nAccuracy:", round(accuracy, 4))
    print("Macro F1:", round(macro_f1, 4))
    print("Balanced Accuracy:", round(balanced_acc, 4))

    print("\nClassification Report:")
    print(classification_report(
        y_test,
        predictions,
        zero_division=0
    ))

    print("Confusion Matrix:")
    print(confusion_matrix(y_test, predictions))

# ------------------------------------------------
# 7. Select model using macro F1
# ------------------------------------------------

best_name = max(
    results,
    key=lambda name: results[name]["macro_f1"]
)

best_model = trained_models[best_name]

print("\nBest model by macro F1:", best_name)

# ------------------------------------------------
# 8. Save model and metadata
# ------------------------------------------------

model_path = os.path.join(
    MODEL_DIR,
    "hcv_classification_model.joblib"
)

joblib.dump(best_model, model_path)

metadata = {
    "dataset": os.path.basename(csv_path),
    "target": "Category",
    "features": X.columns.tolist(),
    "algorithms": results,
    "selected_model": best_name,
    "selection_metric": "macro_f1",
    "random_state": 42
}

with open(
    os.path.join(MODEL_DIR, "hcv_training_metadata.json"),
    "w"
) as file:
    json.dump(metadata, file, indent=4)

print("\n================================")
print("TRAINING COMPLETED")
print("================================")
print("Selected model:", best_name)
print("Saved model:", model_path)
print("Metadata saved in:", MODEL_DIR)