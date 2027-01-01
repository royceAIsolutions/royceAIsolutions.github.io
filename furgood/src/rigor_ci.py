#!/usr/bin/env python3
"""Statistical rigor pack: bootstrap 95% CIs on out-of-fold AUCs + confusion matrices.

Run: ~/.hermes/venvs/furgood/bin/python rigor_ci.py
"""
import json, math, os, sys, warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, brier_score_loss, confusion_matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SKF = StratifiedKFold(5, shuffle=True, random_state=7)


def boot_auc(y, p, n=400, seed=7):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if len(set(y[i])) < 2:
            continue
        out.append(roc_auc_score(y[i], p[i]))
    return [round(float(np.percentile(out, 2.5)), 3), round(float(np.percentile(out, 97.5)), 3)]


def adoption_stats():
    from build_models_v2 import adoption_frame
    d, X, y = adoption_frame()
    m = LogisticRegression(max_iter=3000)
    p = cross_val_predict(m, X, y, cv=SKF, method="predict_proba")[:, 1]
    auc = float(roc_auc_score(y, p))
    cm = confusion_matrix(y, (p >= 0.5).astype(int)).tolist()
    top = p >= np.quantile(p, 0.9)
    return {"n": int(len(y)), "auc": round(auc, 3), "ci95": boot_auc(y, p),
            "brier": round(float(brier_score_loss(y, p)), 3),
            "confusion_at_0.5": cm,
            "top_decile_precision": round(float(y[top].mean()), 3),
            "top_decile_lift": round(float(y[top].mean() / y.mean()), 2)}


def funding_stats():
    d = pd.read_csv(os.path.join(HERE, "data", "dc_cc0", "dc_projects_small.csv"),
                    usecols=["teacher_seq", "cat", "grade", "res", "status", "title_words",
                             "essay_chars", "cost", "School Metro Type",
                             "School Percentage Free Lunch", "School State"],
                    dtype={"cat": str, "grade": str, "res": str, "status": str,
                           "School Metro Type": str}, low_memory=False)
    d = d[d["status"].isin(["Fully Funded", "Expired"])].copy()
    d["cost"] = pd.to_numeric(d["cost"], errors="coerce")
    d = d[(d["cost"] >= 50) & (d["cost"] <= 20000)]
    d["y"] = (d["status"] == "Fully Funded").astype(int)
    d["free_lunch"] = pd.to_numeric(d["School Percentage Free Lunch"], errors="coerce").clip(0, 100)
    d["free_lunch"] = d["free_lunch"].fillna(d["free_lunch"].median())
    d["teacher_seq"] = pd.to_numeric(d["teacher_seq"], errors="coerce").fillna(1).clip(1, 30)
    d["title_words"] = pd.to_numeric(d["title_words"], errors="coerce").fillna(0).clip(0, 40)
    d["essay_chars"] = pd.to_numeric(d["essay_chars"], errors="coerce").fillna(0).clip(0, 20000)
    d = d.dropna(subset=["cat", "grade", "res"])
    rng = np.random.default_rng(7)
    sub = d.iloc[rng.choice(len(d), size=min(250000, len(d)), replace=False)]
    X = pd.DataFrame(index=sub.index)
    X["log_cost"] = np.log(sub["cost"].astype(float))
    X["teacher_seq"] = sub["teacher_seq"].astype(float)
    X["title_words"] = sub["title_words"].astype(float)
    X["log_essay"] = np.log1p(sub["essay_chars"].astype(float))
    X["free_lunch"] = sub["free_lunch"].astype(float)
    for c in sub["cat"].value_counts().head(12).index:
        X["cat_" + c.replace(" ", "_").replace(",", "").replace("&", "and")] = (sub["cat"] == c).astype(float)
    for c in sub["grade"].value_counts().head(7).index:
        X["grade_" + c.replace(" ", "_").replace("-", "_")] = (sub["grade"] == c).astype(float)
    for c in sub["res"].value_counts().head(10).index:
        X["res_" + c.replace(" ", "_").replace(",", "").replace("&", "and")] = (sub["res"] == c).astype(float)
    for m in ["suburban", "rural"]:
        X["metro_" + m] = (sub["School Metro Type"] == m).astype(float)
    for c in sub["School State"].value_counts().head(10).index[1:]:
        X["st_" + c.replace(" ", "_")] = (sub["School State"] == c).astype(float)
    y = sub["y"].values
    Xz = StandardScaler().fit_transform(X.values)
    p = cross_val_predict(LogisticRegression(max_iter=2000), Xz, y, cv=SKF, method="predict_proba")[:, 1]
    top = p >= np.quantile(p, 0.9)
    return {"n_sample": int(len(y)), "auc": round(float(roc_auc_score(y, p)), 3),
            "ci95": boot_auc(y, p),
            "brier": round(float(brier_score_loss(y, p)), 3),
            "confusion_at_0.5": confusion_matrix(y, (p >= 0.5).astype(int)).tolist(),
            "top_decile_precision": round(float(y[top].mean()), 3),
            "top_decile_lift": round(float(y[top].mean() / y.mean()), 2)}


def main():
    ad = adoption_stats(); fu = funding_stats()
    rep = json.load(open(os.path.join(HERE, "models_report.json")))
    rep["rigor"] = {"adoption": ad, "funding_sample250k": fu}
    json.dump(rep, open(os.path.join(HERE, "models_report.json"), "w"), indent=1)
    m = json.load(open(os.path.join(HERE, "models.json")))
    m["metrics"]["rigor"] = rep["rigor"]
    json.dump(m, open(os.path.join(HERE, "models.json"), "w"), indent=1)
    print("ADOPTION", json.dumps(ad))
    print("FUNDING ", json.dumps(fu))


if __name__ == "__main__":
    main()
