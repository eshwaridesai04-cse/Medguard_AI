from typing import Any, Optional
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.models.report import ExtractedParameter


def compute_longitudinal_trends(
    db: Session,
    patient_id: int,
    parameter_code: Optional[str] = None,
) -> dict[str, Any]:
    """
    Build time-series health tracking summaries using Pandas and NumPy
    for Recharts visualization and historical comparison.
    """
    query = db.query(ExtractedParameter).filter(
        ExtractedParameter.patient_id == patient_id,
        ExtractedParameter.value_numeric.isnot(None),
    )
    if parameter_code:
        query = query.filter(ExtractedParameter.parameter_code == parameter_code.upper())

    rows = query.order_by(ExtractedParameter.measured_at.asc(), ExtractedParameter.id.asc()).all()
    if not rows:
        return {"available_parameters": [], "series": []}

    df = pd.DataFrame(
        [
            {
                "id": r.id,
                "report_id": r.report_id,
                "parameter_code": r.parameter_code,
                "parameter_name": r.parameter_name,
                "value": float(r.value_numeric),
                "unit": r.unit or "",
                "ref_low": r.ref_low,
                "ref_high": r.ref_high,
                "status": r.status,
                "measured_at": r.measured_at,
            }
            for r in rows
        ]
    )

    df = df.sort_values(["measured_at", "id"], ascending=True)

    available = (
        df[["parameter_code", "parameter_name", "unit"]]
        .drop_duplicates(subset=["parameter_code"])
        .to_dict(orient="records")
    )

    series_list: list[dict[str, Any]] = []
    for code, grp in df.groupby("parameter_code", sort=False):
        values = grp["value"].to_numpy(dtype=float)
        latest_val = float(values[-1])
        prev_val = float(values[-2]) if len(values) >= 2 else None
        delta = round(latest_val - prev_val, 3) if prev_val is not None else None
        pct_change = (
            round(((latest_val - prev_val) / prev_val) * 100.0, 2)
            if prev_val is not None and abs(prev_val) > 1e-9
            else None
        )

        # Compute simple linear slope when >= 2 points exist
        if len(values) >= 2:
            x = np.arange(len(values), dtype=float)
            slope = float(np.polyfit(x, values, 1)[0])
            rel_slope = abs(slope) / max(abs(float(np.mean(values))), 1e-6)
            if rel_slope < 0.015:
                trend_direction = "stable"
            elif slope > 0:
                trend_direction = "increasing"
            else:
                trend_direction = "decreasing"
        else:
            trend_direction = "baseline_single_point"

        points = []
        for _, row in grp.iterrows():
            points.append(
                {
                    "report_id": int(row["report_id"]),
                    "date": str(row["measured_at"]),
                    "value": round(float(row["value"]), 3),
                    "ref_low": float(row["ref_low"]) if pd.notna(row["ref_low"]) else None,
                    "ref_high": float(row["ref_high"]) if pd.notna(row["ref_high"]) else None,
                    "status": str(row["status"]),
                }
            )

        series_list.append(
            {
                "parameter_code": str(code),
                "parameter_name": str(grp.iloc[-1]["parameter_name"]),
                "unit": str(grp.iloc[-1]["unit"]),
                "latest_value": round(latest_val, 3),
                "previous_value": round(prev_val, 3) if prev_val is not None else None,
                "delta": delta,
                "pct_change": pct_change,
                "mean_value": round(float(np.mean(values)), 3),
                "min_value": round(float(np.min(values)), 3),
                "max_value": round(float(np.max(values)), 3),
                "trend_direction": trend_direction,
                "latest_status": str(grp.iloc[-1]["status"]),
                "ref_low": float(grp.iloc[-1]["ref_low"]) if pd.notna(grp.iloc[-1]["ref_low"]) else None,
                "ref_high": float(grp.iloc[-1]["ref_high"]) if pd.notna(grp.iloc[-1]["ref_high"]) else None,
                "points": points,
            }
        )

    return {"available_parameters": available, "series": series_list}
