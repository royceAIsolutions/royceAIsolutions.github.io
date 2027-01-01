#!/usr/bin/env python3
"""
AI Fur Good — model build v3: goal sizing on real DONATION outcomes (DonorsChoose, CC0).

Data: Kaggle `hanselhansel/donorschoose` (CC0 public domain) — 1.32M classroom funding
projects with cost, category, grade, resource type, teacher history, school poverty and
outcome (Fully Funded vs Expired).  No reward/gift field: a pure donation outcome.

Outputs: updates models.json["funding"], models.json["goal_curve"], models_report.json["funding_v3"]
Run: ~/.hermes/venvs/furgood/bin/python build_models_v3.py
"""
import json, math, os, warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, brier_score_loss

HERE = os.path.dirname(os.path.abspath(__file__))
SKF = StratifiedKFold(5, shuffle=True, random_state=7)


def calib_bins(y, p, k=10):
    q = np.quantile(p, np.linspace(0, 1, k + 1)); q[0], q[-1] = -1e9, 1e9
    idx = np.digitize(p, q[1:-1]); out = []
    for i in range(k):
        m = idx == i
        if m.sum() >= 20:
            out.append({"pred": round(float(p[m].mean()), 3), "obs": round(float(y[m].mean()), 3),
                        "n": int(m.sum())})
    return out


def load():
    d = pd.read_csv(os.path.join(HERE, "data", "dc_cc0", "dc_projects_small.csv"),
                    usecols=["teacher_seq", "ptype", "cat", "grade", "res", "status",
                             "title_words", "essay_chars", "cost", "School Metro Type",
                             "School Percentage Free Lunch", "School State"],
                    dtype={"cat": str, "grade": str, "res": str, "ptype": str,
                           "School Metro Type": str, "status": str}, low_memory=False)
    d = d[d["status"].isin(["Fully Funded", "Expired"])].copy()
    d["cost"] = pd.to_numeric(d["cost"], errors="coerce")
    d = d[(d["cost"] >= 50) & (d["cost"] <= 20000)]
    d["y"] = (d["status"] == "Fully Funded").astype(int)
    d["free_lunch"] = pd.to_numeric(d["School Percentage Free Lunch"], errors="coerce").clip(0, 100)
    d["free_lunch"] = d["free_lunch"].fillna(d["free_lunch"].median())
    d["teacher_seq"] = pd.to_numeric(d["teacher_seq"], errors="coerce").fillna(1).clip(1, 30)
    d["title_words"] = pd.to_numeric(d["title_words"], errors="coerce").fillna(0).clip(0, 40)
    d["essay_chars"] = pd.to_numeric(d["essay_chars"], errors="coerce").fillna(0).clip(0, 20000)
    return d.dropna(subset=["cat", "grade", "res"])


def main():
    d = load()
    print("rows", len(d), "funded rate", round(d.y.mean(), 3))
    top_cat = d["cat"].value_counts().head(12).index.tolist()
    top_grade = d["grade"].value_counts().head(7).index.tolist()
    top_res = d["res"].value_counts().head(10).index.tolist()
    top_state = d["School State"].value_counts().head(10).index.tolist()
    metro_vals = ["urban", "suburban", "rural"]

    X = pd.DataFrame(index=d.index)
    X["log_cost"] = np.log(d["cost"].astype(float))
    X["teacher_seq"] = d["teacher_seq"].astype(float)
    X["title_words"] = d["title_words"].astype(float)
    X["log_essay"] = np.log1p(d["essay_chars"].astype(float))
    X["free_lunch"] = d["free_lunch"].astype(float)
    for c in top_cat:
        X["cat_" + c.replace(" ", "_").replace(",", "").replace("&", "and")] = (d["cat"] == c).astype(float)
    for c in top_grade:
        X["grade_" + c.replace(" ", "_").replace("-", "_")] = (d["grade"] == c).astype(float)
    for c in top_res:
        X["res_" + c.replace(" ", "_").replace(",", "").replace("&", "and")] = (d["res"] == c).astype(float)
    for m in metro_vals[1:]:
        X["metro_" + m] = (d["School Metro Type"] == m).astype(float)
    for c in top_state[1:]:
        X["st_" + c.replace(" ", "_")] = (d["School State"] == c).astype(float)
    y = d["y"].values
    print("features", X.shape)

    sc = StandardScaler(); Xz = sc.fit_transform(X.values)
    lr = LogisticRegression(max_iter=2000)
    p_lr = cross_val_predict(lr, Xz, y, cv=SKF, method="predict_proba")[:, 1]
    lr.fit(Xz, y)
    print(f"logistic CV AUC {roc_auc_score(y, p_lr):.3f}  Brier {brier_score_loss(y, p_lr):.3f}")

    # GBM ceiling on a stratified 250k subsample (cost)
    rng = np.random.default_rng(7)
    idx = rng.choice(len(d), size=min(250000, len(d)), replace=False)
    hgb = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.08, early_stopping=True,
                                         validation_fraction=0.1, random_state=7)
    p_gb = cross_val_predict(hgb, X.values[idx], y[idx], cv=SKF, method="predict_proba")[:, 1]
    gbm_auc = float(roc_auc_score(y[idx], p_gb))
    gbm_brier = float(brier_score_loss(y[idx], p_gb))
    print(f"GBM (250k subsample) CV AUC {gbm_auc:.3f}  Brier {gbm_brier:.3f}")

    # cost deciles
    gq = pd.qcut(d["cost"], 10, duplicates="drop")
    gt = d.groupby(gq, observed=True)["y"].agg(["mean", "count"])
    goal_table = [{"lo": float(iv.left), "hi": float(iv.right), "funded": round(float(r["mean"]), 3),
                   "n": int(r["count"])} for iv, r in gt.iterrows()]
    print("cost deciles:", [(round(r['lo']), round(r['hi']), r['funded']) for r in goal_table])

    cat_table = [{"category": c, "n": int((d["cat"] == c).sum()),
                  "funded": round(float(d.loc[d["cat"] == c, "y"].mean()), 3)} for c in top_cat]

    # reference profile for the site: most common category/grade/resource, suburban, median free lunch
    ref_cat = d["cat"].value_counts().idxmax()
    ref_grade = d["grade"].value_counts().idxmax()
    ref_res = d["res"].value_counts().idxmax()
    ref_state = d["School State"].value_counts().idxmax()
    cols = list(X.columns)
    w = lr.coef_[0]; b0 = float(lr.intercept_[0]); mu = sc.mean_; sd = sc.scale_
    i_cost = cols.index("log_cost")
    ref_vals = {"teacher_seq": float(d["teacher_seq"].median()), "title_words": float(d["title_words"].median()),
                "log_essay": float(np.log1p(d["essay_chars"].median())), "free_lunch": float(d["free_lunch"].median())}
    fixed = 0.0
    for j, c in enumerate(cols):
        if c == "log_cost":
            continue
        xj = ref_vals.get(c)
        if xj is None:
            if c.startswith("cat_"):
                xj = 1.0 if c == "cat_" + ref_cat.replace(" ", "_").replace(",", "").replace("&", "and") else 0.0
            elif c.startswith("grade_"):
                xj = 1.0 if c == "grade_" + ref_grade.replace(" ", "_").replace("-", "_") else 0.0
            elif c.startswith("res_"):
                xj = 1.0 if c == "res_" + ref_res.replace(" ", "_").replace(",", "").replace("&", "and") else 0.0
            elif c.startswith("st_"):
                xj = 1.0 if c == "st_" + ref_state.replace(" ", "_") else 0.0
            elif c.startswith("metro_"):
                xj = 1.0 if c == "metro_suburban" else 0.0
            else:
                xj = 0.0
        fixed += w[j] * (xj - mu[j]) / sd[j]
    site = {
        "columns": ["log_cost"], "coef": {"log_cost": float(w[i_cost])},
        "scaler_mean": {"log_cost": float(mu[i_cost])}, "scaler_scale": {"log_cost": float(sd[i_cost])},
        "intercept": float(b0 + fixed),
        "ref": {"cat": ref_cat, "grade": ref_grade, "res": ref_res, "state": ref_state,
                "teacher_seq": ref_vals["teacher_seq"], "free_lunch": ref_vals["free_lunch"]},
        "n": int(len(d)), "funded_rate": float(y.mean()), "cv_auc": float(roc_auc_score(y, p_lr)),
        "brier": float(brier_score_loss(y, p_lr)), "gbm_auc": gbm_auc, "gbm_brier": gbm_brier,
        "goal_table": goal_table, "category_table": cat_table,
        "median_goal": float(d["cost"].median()),
        "source": "DonorsChoose (Kaggle hanselhansel/donorschoose, CC0) — 1.32M classroom projects",
    }

    def curve(n=40):
        out = []
        for g in np.geomspace(50, 20000, n):
            z = ((math.log(g) - mu[i_cost]) / sd[i_cost]) * w[i_cost] + site["intercept"]
            out.append([round(float(g), 1), round(float(1 / (1 + math.exp(-z))), 4)])
        return out
    goal_curve = curve()

    m = json.load(open(os.path.join(HERE, "models.json")))
    m["funding"] = site
    m["goal_curve"] = goal_curve
    m["meta"]["funding"] = ("DonorsChoose classroom funding (CC0) — 1.32M real projects, "
                            "features: cost, teacher sequence, title/essay length, category, grade, "
                            "resource, school metro/poverty/state")
    m["metrics"].update({"funding_cv_auc": site["cv_auc"], "funding_gbm_auc": gbm_auc,
                         "funding_brier": site["brier"],
                         "funding_note": "DonorsChoose CC0 real donation outcomes (v3)"})
    json.dump(m, open(os.path.join(HERE, "models.json"), "w"), indent=1)

    rep = json.load(open(os.path.join(HERE, "models_report.json")))
    rep["funding_v3"] = {"n": int(len(d)), "funded_rate": float(y.mean()),
                         "logistic_auc": site["cv_auc"], "logistic_brier": site["brier"],
                         "gbm_auc": gbm_auc, "gbm_brier": gbm_brier,
                         "calibration_logistic": calib_bins(y, p_lr),
                         "calibration_gbm": calib_bins(y[idx], p_gb),
                         "goal_table": goal_table, "category_table": cat_table,
                         "ref": site["ref"], "goal_curve": goal_curve,
                         "top_odds": {c: float(math.exp(w[cols.index(c)])) for c in
                                      ["log_cost", "teacher_seq", "title_words", "log_essay", "free_lunch"]}}
    json.dump(rep, open(os.path.join(HERE, "models_report.json"), "w"), indent=1)
    print("ref:", site["ref"])
    print("curve:", [(int(g), p) for g, p in goal_curve[::8]])
    print("odds:", rep["funding_v3"]["top_odds"])
    print("calibration logistic:", rep["funding_v3"]["calibration_logistic"][:5])


if __name__ == "__main__":
    main()
