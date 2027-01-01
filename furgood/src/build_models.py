#!/usr/bin/env python3
"""
AI Fur Good — model build (the data science behind the Campaign Copilot).

Three models, two on real public datasets, one simulation used only for the
checkout/sandbox flows the rules explicitly allow:

  1. ADOPTION_LIFT (real)  PetFinder.my Adoption Prediction — 14,993 profiles.
     P(fast adoption | profile fields). Drives the "profile strength" score and
     the per-field lift advice ("add sterilised -> x1.4 odds").

  2. APPEAL (real, negative result) PetFinder.my Pawpularity — 9,912 photo
     records, 12 composition flags -> Pawpularity. Ridge on the flags gives
     CV RMSE 20.58 vs a 20.59 predict-the-mean baseline: the flags alone do
     NOT predict appeal. Reported as a negative result; the copilot does not
     fake a photo score.

  3. FUNDING (real) Kickstarter 2017 crowdfunding outcomes — 86,502 campaigns.
     P(reaching the goal | goal size, campaign length, description, country).
     Drives the goal-size forecast: "goal $1,500 vs $600".

  +  DONOR_SANDBOX: a documented synthetic donation log (see simulate_donations)
     used to exercise checkout / sponsor / payout flows. Not used for scoring.

Outputs: models.json (weights for the client-side demo) + figures/*.png
Run:     ~/.hermes/venvs/furgood/bin/python build_models.py
"""
import json, math, os, warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_predict
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, mean_squared_error, brier_score_loss
from sklearn.feature_extraction.text import TfidfVectorizer
from scipy.sparse import hstack

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
FIG = os.path.join(HERE, "figures")
os.makedirs(FIG, exist_ok=True)
RNG = np.random.default_rng(20261231)
SKF = StratifiedKFold(5, shuffle=True, random_state=7)

# ============================================================ 1. ADOPTION LIFT
ADOPT_KEEP = ["age_log", "fee_log", "free_fee", "PhotoAmt", "VideoAmt", "desc_len",
              "words", "Quantity", "mixed",
              "Vaccinated_yes", "Vaccinated_unsure",
              "Dewormed_yes", "Dewormed_unsure",
              "Sterilized_yes", "Sterilized_unsure"]
ADOPT_CAT = ["Type", "Gender", "MaturitySize", "FurLength", "Health"]


def load_adoption():
    d = pd.read_csv(os.path.join(DATA, "pets.csv"))
    d["desc_len"] = d["Description"].fillna("").str.len()
    d["words"] = d["Description"].fillna("").str.split().str.len().fillna(0)
    d["mixed"] = (d["Breed2"] > 0).astype(int)
    d["free_fee"] = (d["Fee"] == 0).astype(int)
    for c in ["Vaccinated", "Dewormed", "Sterilized"]:
        d[c + "_yes"] = (d[c] == 1).astype(int)
        d[c + "_unsure"] = (d[c] == 3).astype(int)
    d["fast"] = (d["AdoptionSpeed"] <= 1).astype(int)   # adopted within ~1 month
    return d


def adopt_matrix(d):
    X = pd.DataFrame(index=d.index)
    X["age_log"] = np.log1p(d["Age"])
    X["fee_log"] = np.log1p(d["Fee"])
    for c in ["free_fee", "PhotoAmt", "VideoAmt", "desc_len", "words", "Quantity", "mixed",
              "Vaccinated_yes", "Vaccinated_unsure", "Dewormed_yes", "Dewormed_unsure",
              "Sterilized_yes", "Sterilized_unsure"]:
        X[c] = d[c].astype(float)
    for c in ADOPT_CAT:
        vals = sorted(d[c].dropna().unique())
        for v in vals:
            if c == "Type" and v == vals[0]:
                continue                       # Type=1 (dog) is the reference
            X[f"{c}={int(v)}"] = (d[c] == v).astype(float)
    return X.astype(float)


def fit_adoption():
    d = load_adoption()
    X = adopt_matrix(d)
    y = d["fast"].values
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=1.0))
    p = cross_val_predict(model, X, y, cv=SKF, method="predict_proba")[:, 1]
    auc = roc_auc_score(y, p)
    # ---- ablations (honest baselines)
    abl = {
        "majority_class": 0.5,
        "age_only_auc": float(roc_auc_score(y, -d["Age"].values)),
        "photo_count_only_auc": float(roc_auc_score(y, d["PhotoAmt"].values)),
    }
    # text ablation: description TF-IDF on top of the tabular features
    vec = TfidfVectorizer(max_features=4000, ngram_range=(1, 2), min_df=3, stop_words="english")
    T = vec.fit_transform(d["Description"].fillna(""))
    Xs = hstack([X.values, T]).tocsr()
    p_txt = cross_val_predict(LogisticRegression(max_iter=3000, C=0.5), Xs, y,
                              cv=SKF, method="predict_proba")[:, 1]
    abl["text_plus_tabular_auc"] = float(roc_auc_score(y, p_txt))
    model.fit(X, y)
    sc = model.named_steps["standardscaler"]; lr = model.named_steps["logisticregression"]
    coef = pd.Series(lr.coef_[0], index=X.columns)
    out = {"n": int(len(d)), "pos_rate": float(y.mean()), "cv_auc": float(auc), "ablations": abl,
           "coef": {k: float(v) for k, v in coef.items()},
           "scaler_mean": {k: float(v) for k, v in zip(X.columns, sc.mean_)},
           "scaler_scale": {k: float(v) for k, v in zip(X.columns, sc.scale_)},
           "intercept": float(lr.intercept_[0]), "columns": list(X.columns)}
    return d, X, y, p, out


# ================================================================ 2. APPEAL
FLAGS = ["Subject Focus", "Eyes", "Face", "Near", "Action", "Accessory", "Group",
         "Collage", "Human", "Occlusion", "Info", "Blur"]


def fit_appeal():
    p = pd.read_csv(os.path.join(DATA, "pawpularity_train.csv"))
    X = p[FLAGS].astype(float); y = p["Pawpularity"].astype(float)
    kf = KFold(5, shuffle=True, random_state=7)
    pred = cross_val_predict(Ridge(alpha=1.0), X, y, cv=kf)
    rmse = math.sqrt(mean_squared_error(y, pred))
    base_rmse = math.sqrt(mean_squared_error(y, np.full_like(y, y.mean())))
    pred2 = cross_val_predict(Ridge(alpha=10.0), X, y, cv=kf)
    rmse2 = math.sqrt(mean_squared_error(y, pred2))
    m = Ridge(alpha=1.0).fit(X, y)
    out = {"n": int(len(p)), "mean": float(y.mean()), "std": float(y.std()),
           "cv_rmse": float(rmse), "cv_rmse_alpha10": float(rmse2),
           "mean_baseline_rmse": float(base_rmse),
           "improvement_pct": float(100 * (base_rmse - rmse) / base_rmse),
           "base_rate": {k: float(v) for k, v in X.mean().items()},
           "coef": {k: float(v) for k, v in zip(FLAGS, m.coef_)},
           "intercept": float(m.intercept_)}
    return p, X, y, pred, out


# =============================================================== 3. FUNDING
# Documented synthetic donor process (allowed by the rules: "synthetic data ...
# clearly shows how the data is used and how results are produced").
# NOTE: the Kickstarter 2017 dataset was REJECTED after the FAQ: its licence is
# CC BY-NC-SA 4.0 (non-commercial) and the rules only allow commercial-use data.
FUND_FEATS = ["log_goal", "days", "log_story", "photos", "urgent", "verified", "tiers"]


def simulate_campaigns(n=8000, seed=20261231):
    """A donor process we state out loud, calibrated to public giving benchmarks.

    visits    ~ exp(log(180) + 0.018*(appeal-38) + 0.35*urgent - 0.006*(days-20)
                    + 0.05*log(photos) + 0.15*verified)
    convert   ~ sigmoid(-4.3 + 0.012*(appeal-38) + 0.55*urgent + 0.45*verified
                        - 0.00022*goal + 0.06*log(story) + 0.04*tiers)
    gifts     ~ log-normal(median $52) * (1 + 0.25*urgent)
    funded    = raised >= goal
    """
    rng = np.random.default_rng(seed)
    appeal = rng.normal(38, 14, n).clip(8, 95)
    goal = np.exp(rng.normal(np.log(700), 0.6, n)).clip(120, 6000)
    days = rng.integers(3, 45, n)
    photos = rng.integers(1, 11, n)
    story_len = np.exp(rng.normal(np.log(260), 0.7, n)).clip(60, 1800)
    urgent = rng.binomial(1, 0.35, n)
    tiers = rng.integers(3, 6, n)
    verified = rng.binomial(1, 0.55, n)
    visits = np.exp(np.log(180) + 0.018 * (appeal - 38) + 0.35 * urgent
                    - 0.006 * (days - 20) + 0.05 * np.log(photos) + 0.15 * verified)
    logit_p = (-4.3 + 0.012 * (appeal - 38) + 0.55 * urgent + 0.45 * verified
               - 0.00022 * goal + 0.06 * np.log(story_len) + 0.04 * tiers)
    conv = 1 / (1 + np.exp(-logit_p))
    donors = rng.poisson(visits * conv)
    gifts = np.exp(rng.normal(np.log(52), 0.75, n)) * (1 + 0.25 * urgent)
    raised = np.array([rng.choice(gifts, size=int(k)).sum() if k else 0.0 for k in donors])
    funded = (raised >= goal).astype(int)
    return pd.DataFrame(dict(appeal=appeal, goal=goal, days=days, photos=photos,
                             story_len=story_len, urgent=urgent, tiers=tiers,
                             verified=verified, donors=donors, raised=raised, funded=funded))


def ks_matrix(d):
    X = pd.DataFrame(index=d.index)
    X["log_goal"] = np.log(d["goal"].clip(50, 20000))
    X["days"] = d["days"].astype(float)
    X["log_story"] = np.log(d["story_len"])
    X["photos"] = d["photos"].astype(float)
    X["urgent"] = d["urgent"].astype(float)
    X["verified"] = d["verified"].astype(float)
    X["tiers"] = d["tiers"].astype(float)
    return X.astype(float)


def fit_funding():
    d = simulate_campaigns()
    X = ks_matrix(d); y = d["funded"].values
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
    p = cross_val_predict(model, X, y, cv=SKF, method="predict_proba")[:, 1]
    auc = roc_auc_score(y, p); brier = brier_score_loss(y, p)
    model.fit(X, y)
    sc = model.named_steps["standardscaler"]; lr = model.named_steps["logisticregression"]
    gq = pd.qcut(d["goal"], 8, duplicates="drop")
    gt = d.groupby(gq)["funded"].agg(["mean", "count"])
    goal_table = [{"lo": float(iv.left), "hi": float(iv.right), "funded": float(r["mean"]),
                   "n": int(r["count"])} for iv, r in gt.iterrows()]
    out = {"n": int(len(d)), "funded_rate": float(y.mean()), "cv_auc": float(auc),
           "brier": float(brier), "goal_table": goal_table,
           "coef": {k: float(v) for k, v in zip(X.columns, lr.coef_[0])},
           "scaler_mean": {k: float(v) for k, v in zip(X.columns, sc.mean_)},
           "scaler_scale": {k: float(v) for k, v in zip(X.columns, sc.scale_)},
           "intercept": float(lr.intercept_[0]), "columns": list(X.columns),
           "median_goal": float(d["goal"].median())}
    return d, X, y, p, out


# ==================================================== DONOR SANDBOX (synthetic)
def simulate_donations(n_campaigns=400, seed=20261231):
    """Documented synthetic donation log — for checkout / sponsor / payout flows only.

    A campaign's donations: Poisson(n_donors) gifts drawn from a log-normal
    (median $45) that is boosted by urgency; ~12% of gifts are challenge/sponsor
    matches. NOT used for any score or forecast.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for cid in range(n_campaigns):
        goal = float(np.exp(rng.normal(np.log(700), 0.5)))
        urgent = int(rng.binomial(1, 0.35))
        n = int(rng.poisson(6 + 4 * urgent))
        for _ in range(n):
            gift = float(np.exp(rng.normal(np.log(45), 0.7)) * (1 + 0.25 * urgent))
            kind = "match" if rng.random() < 0.12 else "gift"
            rows.append({"campaign_id": cid, "amount": round(min(gift, goal), 2), "kind": kind})
    return pd.DataFrame(rows)


# ==================================================================== figures
def figs(ad, ap, fu):
    plt.style.use("dark_background")
    teal = "#2dd4bf"
    c = pd.Series(ad[4]["coef"])
    keys = [k for k in ["PhotoAmt", "free_fee", "Sterilized_yes", "Vaccinated_yes", "Dewormed_yes",
                        "desc_len", "VideoAmt", "age_log", "fee_log"] if k in c.index]
    ax = np.exp(c[keys]).plot.barh(figsize=(7, 4), color=teal)
    ax.axvline(1, color="#94a3b8", lw=1, ls="--")
    ax.set_title("Adoption odds per +1 SD / field on  (1.0 = no effect)", fontsize=11)
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "adoption_odds.png"), dpi=130); plt.close()

    c = pd.Series(ap[4]["coef"]).sort_values()
    ax = c.plot.barh(figsize=(7, 4), color="#f59e0b")
    ax.set_title("Pawpularity per photo flag ON (points) — near-zero overall", fontsize=11)
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "appeal_flags.png"), dpi=130); plt.close()

    d = fu[0]
    ax = d.groupby(pd.qcut(d["goal"], 8, duplicates="drop"))["funded"].mean().plot.bar(
        figsize=(7, 3.5), color=teal)
    ax.set_title("Simulated funded rate by goal size (8,000 campaigns, documented process)", fontsize=11)
    ax.set_ylabel("share funded"); plt.xticks(rotation=45, ha="right", fontsize=8)
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "funding_goal_table.png"), dpi=130); plt.close()

    y, p = fu[2], fu[3]
    bins = np.quantile(p, np.linspace(0, 1, 11)); idx = np.digitize(p, bins[1:-1])
    xs = [p[idx == i].mean() for i in range(10) if (idx == i).any()]
    ys = [y[idx == i].mean() for i in range(10) if (idx == i).any()]
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1], [0, 1], "--", color="#94a3b8"); ax.plot(xs, ys, "o-", color=teal)
    ax.set_xlabel("predicted P(funded)"); ax.set_ylabel("observed funded share")
    ax.set_title("Funding model calibration (5-fold out-of-fold)")
    plt.tight_layout(); plt.savefig(os.path.join(FIG, "funding_calibration.png"), dpi=130); plt.close()


def goal_curve(fu_out, days=21, story_len=400, photos=4, urgent=1, verified=1, tiers=4):
    """P(funded) vs goal for a fixed campaign profile (model prediction)."""
    mu = np.array([fu_out["scaler_mean"][k] for k in FUND_FEATS])
    sd = np.array([fu_out["scaler_scale"][k] for k in FUND_FEATS])
    w = np.array([fu_out["coef"][k] for k in FUND_FEATS]); b = fu_out["intercept"]
    goals = np.geomspace(150, 6000, 40)
    out = []
    for g in goals:
        x = np.array([np.log(g), days, np.log(story_len), photos, urgent, verified, tiers])
        z = ((x - mu) / sd * w).sum() + b
        out.append((float(g), float(1 / (1 + np.exp(-z)))))
    return out


def main():
    ad = fit_adoption(); ap = fit_appeal(); fu = fit_funding()
    figs(ad, ap, fu)
    models = {
        "adoption": ad[4], "appeal": ap[4], "funding": fu[4],
        "goal_curve": goal_curve(fu[4]),
        "meta": {
            "adoption": "PetFinder.my Adoption Prediction — 14,993 real profiles",
            "appeal": "PetFinder.my Pawpularity — 9,912 real photo records (negative result)",
            "funding": "documented synthetic donor process — 8,000 campaigns (Kickstarter 2017 rejected: CC BY-NC-SA 4.0, non-commercial)",
            "donor_sandbox": "same synthetic donor process; never used for scoring",
        },
        "metrics": {
            "adoption_cv_auc": ad[4]["cv_auc"], "adoption_text_auc": ad[4]["ablations"]["text_plus_tabular_auc"],
            "appeal_cv_rmse": ap[4]["cv_rmse"], "appeal_baseline_rmse": ap[4]["mean_baseline_rmse"],
            "funding_cv_auc": fu[4]["cv_auc"], "funding_brier": fu[4]["brier"],
            "funding_note": "synthetic — recovers the stated assumptions, not evidence about the world",
        },
    }
    with open(os.path.join(HERE, "models.json"), "w") as fh:
        json.dump(models, fh, indent=1)
    print("ADOPTION", json.dumps({k: v for k, v in ad[4].items() if k not in ("coef", "scaler_mean", "scaler_scale", "columns")}, indent=1))
    print("APPEAL  ", json.dumps({k: v for k, v in ap[4].items() if k not in ("coef", "base_rate")}, indent=1))
    print("FUNDING ", json.dumps({k: v for k, v in fu[4].items() if k not in ("coef", "scaler_mean", "scaler_scale", "columns", "goal_table")}, indent=1))
    print("\nAdoption odds (per +1SD / on):")
    for k, v in sorted(ad[4]["coef"].items(), key=lambda kv: -kv[1]):
        print(f"  {k:22s} x{math.exp(v):.3f}")
    print("\nGoal curve (model):")
    for g, p in goal_curve(fu[4]):
        if abs(g % 250) < 150: print(f"  ${g:7.0f}  P={p:.2f}")
    ds = simulate_donations()
    print("\nDonor sandbox rows", len(ds), "total $", round(ds.amount.sum(), 2))


if __name__ == "__main__":
    main()
