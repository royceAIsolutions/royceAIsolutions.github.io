#!/usr/bin/env python3
"""
AI Fur Good — model build v2 (data-science upgrade).

Changes vs v1:
  * FUNDING is now trained on REAL crowdfunding outcomes:
    Kaggle `ulrikthygepedersen/kickstarter-projects` — 331,462 finished campaigns
    (Successful 133,851 / Failed 197,611), licence **CC BY 4.0** (commercial use OK,
    unlike the CC BY-NC-SA 2017 set we rejected).  Excludes Pledged/Backers — those
    are the outcome, not features.
  * ADOPTION gains a gradient-boosting ceiling next to the interpretable logistic,
    a text-augmented variant, calibration bins, slice error analysis and permutation
    importance.  The shipped product still uses the interpretable logistic (35
    coefficients evaluated in the browser, $0) — the GBM number is reported honestly
    as the ceiling.
  * Exports models.json (site payload) + models_report.json (all metrics for writeup)

Run: ~/.hermes/venvs/furgood/bin/python build_models_v2.py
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
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import TruncatedSVD
from scipy.sparse import hstack, csr_matrix

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
SKF = StratifiedKFold(5, shuffle=True, random_state=7)
rng = np.random.default_rng(20261231)


def calib_bins(y, p, k=10):
    q = np.quantile(p, np.linspace(0, 1, k + 1))
    q[0], q[-1] = -1e9, 1e9
    idx = np.digitize(p, q[1:-1])
    out = []
    for i in range(k):
        m = idx == i
        if m.sum() >= 10:
            out.append({"pred": round(float(p[m].mean()), 3),
                        "obs": round(float(y[m].mean()), 3), "n": int(m.sum())})
    return out


# ================================================================= ADOPTION v2
COLS = ["age_log", "fee_log", "free_fee", "PhotoAmt", "VideoAmt", "desc_len", "words",
        "Quantity", "mixed", "Vaccinated_yes", "Vaccinated_unsure", "Dewormed_yes",
        "Dewormed_unsure", "Sterilized_yes", "Sterilized_unsure"]
CAT = ["Type", "Gender", "MaturitySize", "FurLength", "Health"]


def adoption_frame():
    d = pd.read_csv(os.path.join(DATA, "pets.csv"))
    d["desc_len"] = d["Description"].fillna("").str.len()
    d["words"] = d["Description"].fillna("").str.split().str.len().fillna(0)
    d["mixed"] = (d["Breed2"] > 0).astype(int)
    d["free_fee"] = (d["Fee"] == 0).astype(int)
    for c in ["Vaccinated", "Dewormed", "Sterilized"]:
        d[c + "_yes"] = (d[c] == 1).astype(int)
        d[c + "_unsure"] = (d[c] == 3).astype(int)
    X = pd.DataFrame(index=d.index)
    X["age_log"] = np.log1p(d["Age"])
    X["fee_log"] = np.log1p(d["Fee"])
    for c in COLS[2:]:
        X[c] = d[c].astype(float)
    for c in CAT:
        for v in sorted(d[c].dropna().unique()):
            if c == "Type" and v == 1:
                continue
            X[f"{c}={int(v)}"] = (d[c] == v).astype(float)
    d["fast"] = (d["AdoptionSpeed"] <= 1).astype(int)
    y = d["fast"].values
    return d, X.astype(float), y


def adoption_v2():
    d, X, y = adoption_frame()
    rep = {"n": int(len(d)), "pos_rate": float(y.mean())}

    # (a) interpretable logistic — what the browser ships
    lr = LogisticRegression(max_iter=3000)
    p_lr = cross_val_predict(lr, X, y, cv=SKF, method="predict_proba")[:, 1]
    rep["logistic_auc"] = float(roc_auc_score(y, p_lr))
    rep["logistic_brier"] = float(brier_score_loss(y, p_lr))
    rep["logistic_calibration"] = calib_bins(y, p_lr)

    # (b) gradient boosting on tabular
    hgb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06,
                                         max_leaf_nodes=31, early_stopping=True,
                                         validation_fraction=0.12, random_state=7)
    p_gb = cross_val_predict(hgb, X, y, cv=SKF, method="predict_proba")[:, 1]
    rep["gbm_auc"] = float(roc_auc_score(y, p_gb))
    rep["gbm_brier"] = float(brier_score_loss(y, p_gb))
    rep["gbm_calibration"] = calib_bins(y, p_gb)

    # (c) text: TF-IDF -> logistic on sparse [tabular | text]
    vec = TfidfVectorizer(max_features=4000, ngram_range=(1, 2), min_df=3, stop_words="english")
    T = vec.fit_transform(d["Description"].fillna(""))
    Xs = hstack([csr_matrix(StandardScaler().fit_transform(X.values)), T]).tocsr()
    p_txt = cross_val_predict(LogisticRegression(max_iter=3000, C=0.5), Xs, y,
                              cv=SKF, method="predict_proba")[:, 1]
    rep["logistic_text_auc"] = float(roc_auc_score(y, p_txt))

    # (d) text via SVD components + GBM
    svd = TruncatedSVD(48, random_state=7)
    S = svd.fit_transform(T)
    Xg = np.hstack([X.values, S])
    p_gbt = cross_val_predict(HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06,
                                                             max_leaf_nodes=31, early_stopping=True,
                                                             validation_fraction=0.12, random_state=7),
                              Xg, y, cv=SKF, method="predict_proba")[:, 1]
    rep["gbm_text_auc"] = float(roc_auc_score(y, p_gbt))

    # baselines
    rep["baselines"] = {
        "majority": 0.5,
        "age_only_auc": float(roc_auc_score(y, -d["Age"].values)),
        "photo_count_only_auc": float(roc_auc_score(y, d["PhotoAmt"].values)),
        "random_forest_smoke_note": "see notebook",
    }

    # error slices on the best model (GBM)
    d2 = d.copy(); d2["p"] = p_gb
    d2["age_band"] = pd.cut(d2["Age"], [-1, 3, 12, 36, 400],
                            labels=["0-3 mo", "4-12 mo", "13-36 mo", "37+ mo"])
    slices = {}
    for col in ["age_band", "Health", "MaturitySize", "Type"]:
        rows = []
        for v, g in d2.groupby(col, observed=True):
            if len(g) >= 200:
                rows.append({"value": str(v), "n": int(len(g)),
                             "fast_rate": round(float(g["fast"].mean()), 3),
                             "auc": round(float(roc_auc_score(g["fast"], g["p"])), 3),
                             "mean_pred": round(float(g["p"].mean()), 3)})
        slices[col] = rows
    rep["slices"] = slices

    # permutation importance on GBM (holdout, 2 repeats)
    from sklearn.inspection import permutation_importance
    from sklearn.model_selection import train_test_split
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, stratify=y, random_state=7)
    g = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_leaf_nodes=31,
                                       early_stopping=True, validation_fraction=0.12, random_state=7)
    g.fit(Xtr, ytr)
    pi = permutation_importance(g, Xte, yte, scoring="roc_auc", n_repeats=2, random_state=7)
    order = np.argsort(-pi.importances_mean)[:12]
    rep["permutation_importance"] = [{"feature": X.columns[i],
                                      "drop_auc": round(float(pi.importances_mean[i]), 4)}
                                     for i in order]

    # shipped logistic coefficients (standardised)
    sc = StandardScaler(); Xz = sc.fit_transform(X)
    m = LogisticRegression(max_iter=3000).fit(Xz, y)
    coef = dict(zip(X.columns, [float(v) for v in m.coef_[0]]))
    return rep, coef, dict(zip(X.columns, [float(v) for v in sc.mean_])), \
        dict(zip(X.columns, [float(v) for v in sc.scale_])), float(m.intercept_[0]), list(X.columns)


# ================================================================= FUNDING v2
def funding_v2():
    ks = pd.read_csv(os.path.join(DATA, "ks_ccby", "kickstarter_projects.csv"),
                     usecols=["Name", "Category", "Country", "Launched", "Deadline", "Goal", "State"])
    ks = ks[ks["State"].isin(["Successful", "Failed"])].copy()
    ks["funded"] = (ks["State"] == "Successful").astype(int)
    ln = pd.to_datetime(ks["Launched"], errors="coerce")
    dl = pd.to_datetime(ks["Deadline"], errors="coerce")
    ks["days"] = (dl - ln).dt.total_seconds() / 86400.0
    ks["month"] = ln.dt.month
    ks["year"] = ln.dt.year
    ks["name_words"] = ks["Name"].fillna("").str.split().str.len()
    ks = ks[(ks["days"] > 0) & (ks["days"] <= 120) & (ks["Goal"] > 0) & ks["year"].notna()].copy()
    ks = ks[(ks["year"] >= 2009) & (ks["year"] <= 2023)]
    ks["log_goal"] = np.log(ks["Goal"].clip(1, 1e6))
    ks["days"] = ks["days"].clip(1, 90)
    ks["name_words"] = ks["name_words"].clip(0, 30)

    top_cat = ks["Category"].value_counts().head(12).index.tolist()
    top_cty = ks["Country"].value_counts().head(8).index.tolist()
    X = pd.DataFrame(index=ks.index)
    X["log_goal"] = ks["log_goal"].astype(float)
    X["days"] = ks["days"].astype(float)
    X["name_words"] = ks["name_words"].astype(float)
    for c in top_cat:
        X["cat_" + c.replace(" ", "_").replace("&", "and")] = (ks["Category"] == c).astype(float)
    for c in top_cty:
        X["cty_" + c.replace(" ", "_")] = (ks["Country"] == c).astype(float)
    for mth in range(1, 13):
        if mth == 6:
            continue                      # June = reference month
        X[f"month_{mth}"] = (ks["month"] == mth).astype(float)
    y = ks["funded"].values

    # interpretable logistic (the shipped curve)
    sc = StandardScaler(); Xz = sc.fit_transform(X.values)
    lr = LogisticRegression(max_iter=2000)
    p_lr = cross_val_predict(lr, Xz, y, cv=SKF, method="predict_proba")[:, 1]
    lr.fit(Xz, y)

    # ceiling: gradient boosting
    hgb = HistGradientBoostingClassifier(max_iter=250, learning_rate=0.08, max_leaf_nodes=31,
                                         early_stopping=True, validation_fraction=0.1, random_state=7)
    p_gb = cross_val_predict(hgb, X.values, y, cv=SKF, method="predict_proba")[:, 1]

    rep = {"n": int(len(ks)), "funded_rate": float(y.mean()),
           "logistic_auc": float(roc_auc_score(y, p_lr)), "logistic_brier": float(brier_score_loss(y, p_lr)),
           "gbm_auc": float(roc_auc_score(y, p_gb)), "gbm_brier": float(brier_score_loss(y, p_gb)),
           "logistic_calibration": calib_bins(y, p_lr),
           "gbm_calibration": calib_bins(y, p_gb),
           "median_goal": float(ks["Goal"].median()),
           "median_days": float(ks["days"].median()),
           "median_name_words": float(ks["name_words"].median()),
           "source": "Kaggle ulrikthygepedersen/kickstarter-projects · CC BY 4.0 · "
                     "331k finished campaigns (Successful 133,851 / Failed 197,611)"}

    # funded rate by goal decile (real) + by category
    gq = pd.qcut(ks["Goal"], 10, duplicates="drop")
    gt = ks.groupby(gq, observed=True)["funded"].agg(["mean", "count"])
    rep["goal_table"] = [{"lo": float(iv.left), "hi": float(iv.right),
                          "funded": round(float(r["mean"]), 3), "n": int(r["count"])}
                         for iv, r in gt.iterrows()]
    rep["category_table"] = [{"category": c, "n": int((ks["Category"] == c).sum()),
                              "funded": round(float(ks.loc[ks["Category"] == c, "funded"].mean()), 3)}
                             for c in top_cat]

    # reference profile for the site: June, United States, Film & Video, median words
    ref = {"name_words": rep["median_name_words"], "days": 30.0}
    cols = list(X.columns)
    mu = sc.mean_; sd = sc.scale_; w = lr.coef_[0]; b = float(lr.intercept_[0])
    i_goal, i_days, i_words = cols.index("log_goal"), cols.index("days"), cols.index("name_words")
    fixed = 0.0
    for j, c in enumerate(cols):
        if j in (i_goal, i_days, i_words):
            continue
        xj = 1.0 if c == "cty_United_States" or c == "cat_Film_and_Video" else 0.0
        fixed += w[j] * (xj - mu[j]) / sd[j]
    funding_site = {
        "columns": ["log_goal", "days", "name_words"],
        "coef": {"log_goal": float(w[i_goal]), "days": float(w[i_days]), "name_words": float(w[i_words])},
        "scaler_mean": {"log_goal": float(mu[i_goal]), "days": float(mu[i_days]),
                        "name_words": float(mu[i_words])},
        "scaler_scale": {"log_goal": float(sd[i_goal]), "days": float(sd[i_days]),
                         "name_words": float(sd[i_words])},
        "intercept": float(b + fixed),
        "ref": ref,
        "n": rep["n"], "funded_rate": rep["funded_rate"], "cv_auc": rep["logistic_auc"],
        "brier": rep["logistic_brier"], "gbm_auc": rep["gbm_auc"],
        "goal_table": rep["goal_table"], "median_goal": rep["median_goal"],
    }
    return rep, funding_site


def goal_curve_from(fs, n=40):
    """P(funded) vs goal for the reference profile, from the real logistic."""
    out = []
    for g in np.geomspace(50, 50000, n):
        x = np.array([math.log(g), fs["ref"]["days"], fs["ref"]["name_words"]])
        mu = np.array([fs["scaler_mean"][k] for k in fs["columns"]])
        sd = np.array([fs["scaler_scale"][k] for k in fs["columns"]])
        w = np.array([fs["coef"][k] for k in fs["columns"]])
        z = ((x - mu) / sd * w).sum() + fs["intercept"]
        out.append([round(float(g), 1), round(float(1 / (1 + math.exp(-z))), 4)])
    return out


def main():
    print("adoption v2 …")
    rep_a, coef, mu, sd, b, cols = adoption_v2()
    print("funding v2 …")
    rep_f, fs = funding_v2()

    m = json.load(open(os.path.join(HERE, "models.json")))
    m["adoption"]["coef"] = coef
    m["adoption"]["scaler_mean"] = mu
    m["adoption"]["scaler_scale"] = sd
    m["adoption"]["intercept"] = b
    m["adoption"]["columns"] = cols
    m["adoption"]["cv_auc"] = rep_a["logistic_auc"]
    m["adoption"]["ablations"] = {
        "majority_class": 0.5,
        "age_only_auc": rep_a["baselines"]["age_only_auc"],
        "photo_count_only_auc": rep_a["baselines"]["photo_count_only_auc"],
        "text_plus_tabular_auc": rep_a["logistic_text_auc"],
        "gbm_auc": rep_a["gbm_auc"],
        "gbm_text_auc": rep_a["gbm_text_auc"],
    }
    m["funding"] = fs
    m["goal_curve"] = goal_curve_from(fs)
    m["meta"]["funding"] = ("Kickstarter projects (CC BY 4.0, 331,462 finished campaigns) — "
                            "P(funded | goal, length, title, category, country, month)")
    m["metrics"].update({
        "adoption_cv_auc": rep_a["logistic_auc"], "adoption_gbm_auc": rep_a["gbm_auc"],
        "adoption_text_auc": rep_a["logistic_text_auc"], "adoption_gbm_text_auc": rep_a["gbm_text_auc"],
        "funding_cv_auc": rep_f["logistic_auc"], "funding_gbm_auc": rep_f["gbm_auc"],
        "funding_brier": rep_f["logistic_brier"],
        "funding_note": "real Kickstarter outcomes, CC BY 4.0 (previous synthetic model retired)",
    })
    json.dump(m, open(os.path.join(HERE, "models.json"), "w"), indent=1)
    json.dump({"adoption": rep_a, "funding": rep_f, "goal_curve": m["goal_curve"]},
              open(os.path.join(HERE, "models_report.json"), "w"), indent=1)

    print("\n== ADOPTION v2")
    for k in ["n", "pos_rate", "logistic_auc", "gbm_auc", "logistic_text_auc", "gbm_text_auc",
              "logistic_brier", "gbm_brier"]:
        print(f"  {k:20s} {rep_a[k]:.4f}")
    print("  baselines:", rep_a["baselines"])
    print("  slices health:", rep_a["slices"]["Health"])
    print("  slices age:", rep_a["slices"]["age_band"])
    print("  top importance:", rep_a["permutation_importance"][:6])

    print("\n== FUNDING v2")
    for k in ["n", "funded_rate", "logistic_auc", "gbm_auc", "logistic_brier", "gbm_brier", "median_goal"]:
        print(f"  {k:20s} {rep_f[k]}")
    print("  goal table:", [(round(r['lo']), round(r['hi']), r['funded']) for r in rep_f["goal_table"]])
    print("  categories:", rep_f["category_table"][:5])
    print("  curve sample:", [(int(g), p) for g, p in m["goal_curve"][::8]])


if __name__ == "__main__":
    main()
