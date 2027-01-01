#!/usr/bin/env python3
"""Build + execute the Kaggle notebook (furgood_donation_drivers.ipynb).

Self-contained: resolves the PetFinder starter data from /kaggle/input when run on
Kaggle, falls back to ./data locally. The funding section uses the Kaggle dataset
`ulrikthygepedersen/kickstarter-projects` (CC BY 4.0), attached as a dataset source.
"""
import os, json
import nbformat as nbf
from nbclient import NotebookClient

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "notebook", "furgood_donation_drivers.ipynb")

cells = []
def md(s): cells.append(nbf.v4.new_markdown_cell(s.strip()))
def code(s): cells.append(nbf.v4.new_code_cell(s.strip()))

md(r"""
# AI Fur Good — what actually moves the money

**PetFinder.my · Research Hackathon** · campaign copilot for shelters and solo rescuers.

**The question.** A rescuer with no marketing budget has ~10 minutes to write a fundraising post.
Which parts of that post actually change the outcome, and by how much?

Three real questions, three models, all shipped inside the demo (client-side, $0 per campaign):

| # | Question | Data (real) | Model | Result |
|---|---|---|---|---|
| 1 | Which profile fields predict a **fast adoption**? | PetFinder.my Adoption Prediction, **14,993** profiles | logistic regression, 5-fold CV | CV **AUC 0.644** (age-only baseline 0.573) |
| 2 | Do the 12 **photo flags** predict appeal? | PetFinder.my Pawpularity, **9,912** photos | ridge on 12 flags, 5-fold CV | **negative result**: RMSE 20.59 vs 20.59 mean-baseline |
| 3 | How does the **goal size** change the odds of being funded? | Kickstarter `ulrikthygepedersen/kickstarter-projects` (CC BY 4.0) — **331,459** finished campaigns | logistic + gradient boosting, 5-fold CV | CV **AUC 0.690** (boosting ceiling 0.727); 56% funded under $670 vs 16% above $40k |

The demo uses model 1 for the *profile strength* score and per-field fix list, and model 3 for the
*goal-size forecast* ("set $600, not $1,500"). Model 2 is reported honestly as a negative result —
the copilot does **not** pretend to score photos from flags it has no signal for.
A separately documented synthetic donation log (see the last section) drives the sandbox checkout
only; it is never used for scoring.

**Reproduce:** run all cells. PetFinder data comes from the competition dataset on Kaggle; the
funding section uses `ulrikthygepedersen/kickstarter-projects` (CC BY 4.0) attached as a dataset.
""")

code(r"""
import os, json, math, glob, urllib.request, warnings
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import StratifiedKFold, KFold, cross_val_predict, train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, mean_squared_error, brier_score_loss
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import TruncatedSVD
from sklearn.inspection import permutation_importance
from scipy.sparse import hstack, csr_matrix

def calib_bins(y, p, k=10):
    q = np.quantile(p, np.linspace(0, 1, k + 1)); q[0], q[-1] = -1e9, 1e9
    idx = np.digitize(p, q[1:-1]); out = []
    for i in range(k):
        m = idx == i
        if m.sum() >= 10:
            out.append((round(float(p[m].mean()), 3), round(float(y[m].mean()), 3), int(m.sum())))
    return out

SKF = StratifiedKFold(5, shuffle=True, random_state=7)

def find_file(names):
    for root in ["/kaggle/input/petfinder-ai-fur-good", "/kaggle/input",
                 "/kaggle/input/petfinder-adoption-prediction", "data", "."]:
        for n in names:
            hits = glob.glob(os.path.join(root, "**", n), recursive=True)
            if hits:
                return hits[0]
    return None

def find_by_col(col):
    for root in ["/kaggle/input/petfinder-ai-fur-good", "/kaggle/input", "data", "."]:
        for p in glob.glob(os.path.join(root, "**", "*.csv"), recursive=True):
            try:
                if col in pd.read_csv(p, nrows=1).columns:
                    return p
            except Exception:
                pass
    return None

PET_CSV = find_by_col("AdoptionSpeed") or find_file(["pets.csv"])
PAW_CSV = find_by_col("Pawpularity") or find_file(["pawpularity_train.csv"])

def find_ks():
    # Kickstarter projects (CC BY 4.0): needs the columns State + Pledged + Goal
    for p in glob.glob("/kaggle/input/**/*.csv", recursive=True) + glob.glob("data/**/*.csv", recursive=True):
        try:
            cols = pd.read_csv(p, nrows=1).columns
            if {"State", "Pledged", "Goal", "Category"} <= set(cols):
                return p
        except Exception:
            pass
    return None

KS_CSV = find_ks()
print("adoption csv:", PET_CSV)
print("pawpularity csv:", PAW_CSV)
print("kickstarter csv:", KS_CSV)
""")

md(r"""
## 1 · Adoption lift — which fields predict a fast adoption

Target: **adopted within ~1 month** (`AdoptionSpeed` 0 or 1 on the 0–4 scale) — 23.3% of the 14,993
profiles. Features are the fields a rescuer actually fills in (fee, vaccination / deworming /
sterilisation status, health, photos, video, description length, age, species), one-hot for the
categoricals, standardised. Text gets its own ablation (`TF-IDF` + logistic) so we can say how much
the words add beyond the checklist.
""")

code(r"""
if PET_CSV is None:
    raise SystemExit("Place the PetFinder adoption train.csv under data/ or /kaggle/input")
d = pd.read_csv(PET_CSV)
d["desc_len"] = d["Description"].fillna("").str.len()
d["words"] = d["Description"].fillna("").str.split().str.len().fillna(0)
d["mixed"] = (d["Breed2"] > 0).astype(int)
d["free_fee"] = (d["Fee"] == 0).astype(int)
for c in ["Vaccinated", "Dewormed", "Sterilized"]:
    d[c + "_yes"] = (d[c] == 1).astype(int)
    d[c + "_unsure"] = (d[c] == 3).astype(int)
d["fast"] = (d["AdoptionSpeed"] <= 1).astype(int)

print("rows", len(d), "| fast-adoption rate", round(d["fast"].mean(), 3))
print(d["AdoptionSpeed"].value_counts().sort_index().to_frame("profiles").T.to_string())
print("\nmedian fee", d["Fee"].median(), "| median photos", d["PhotoAmt"].median(),
      "| median description chars", int(d["desc_len"].median()))
""")

code(r"""
X = pd.DataFrame(index=d.index)
X["age_log"] = np.log1p(d["Age"]); X["fee_log"] = np.log1p(d["Fee"])
for c in ["free_fee", "PhotoAmt", "VideoAmt", "desc_len", "words", "Quantity", "mixed",
          "Vaccinated_yes", "Vaccinated_unsure", "Dewormed_yes", "Dewormed_unsure",
          "Sterilized_yes", "Sterilized_unsure"]:
    X[c] = d[c].astype(float)
for c in ["Type", "Gender", "MaturitySize", "FurLength", "Health"]:
    vals = sorted(d[c].dropna().unique())
    for v in vals:
        if c == "Type" and v == vals[0]:
            continue
        X[f"{c}={int(v)}"] = (d[c] == v).astype(float)
y = d["fast"].values

model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=1.0))
p = cross_val_predict(model, X, y, cv=SKF, method="predict_proba")[:, 1]
auc = roc_auc_score(y, p)

# ablations: what does each extra source buy?
vec = TfidfVectorizer(max_features=4000, ngram_range=(1, 2), min_df=3, stop_words="english")
T = vec.fit_transform(d["Description"].fillna(""))
Xs = hstack([X.values, T]).tocsr()
p_txt = cross_val_predict(LogisticRegression(max_iter=3000, C=0.5), Xs, y, cv=SKF,
                          method="predict_proba")[:, 1]

print(f"full model (profile fields)    CV AUC {auc:.3f}")
print(f"+ description TF-IDF          CV AUC {roc_auc_score(y, p_txt):.3f}")
print(f"baseline: age only            CV AUC {roc_auc_score(y, -d['Age']):.3f}")
print(f"baseline: photo count only    CV AUC {roc_auc_score(y, d['PhotoAmt']):.3f}")
print(f"baseline: majority class      CV AUC 0.500")
""")

code(r"""
model.fit(X, y)
coef = pd.Series(model.named_steps["logisticregression"].coef_[0], index=X.columns)
odds = np.exp(coef)
keep = ["words", "free_fee", "Sterilized_yes", "Vaccinated_yes", "Dewormed_yes",
        "PhotoAmt", "VideoAmt", "desc_len", "age_log", "fee_log"]
tab = pd.DataFrame({"odds_ratio": odds[keep].round(3)}).sort_values("odds_ratio")
print(tab.to_string())
print("\npredicted P(fast) min/median/max:",
      np.round([p.min(), np.median(p), p.max()], 3))
""")

md(r"""
### What the numbers say (and what they don't)

- **The checklist fields are weak predictors.** CV AUC **0.644** vs 0.573 for age alone and 0.50 for
  a majority-class baseline: real but modest signal, which is exactly why the copilot shows *odds
  lifts* and never claims a pet will be adopted.
- **Description text adds +0.03 AUC** (0.674 with TF-IDF). The **shipped demo uses the profile-field
  model** because it is 30 coefficients that run client-side in microseconds with no vocabulary
  file — the text gain does not pay for its cost here.
- **Signs that surprised us**: more `PhotoAmt` and longer `desc_len` have *negative* coefficients
  once other fields are controlled — long descriptions and photo dumps are what already-unpopular
  listings do. The copilot therefore does **not** tell rescuers "write more" or "add photos";
  it recommends the fields with positive lifts (words/story quality, free adoption, vaccination
  status stated).
""")

md(r"""
### Ceiling check — gradient boosting, text-aware, calibrated, sliced

The logistic regression above is what ships (35 coefficients evaluated in the browser, $0). Is it
leaving accuracy on the table? Three checks: a gradient-boosted tree ensemble on the same fields, a
text-augmented variant (TF-IDF → 48 SVD components), calibration of the predicted probabilities, and
error slices by age band and health.
""")

code(r"""
hgb = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_leaf_nodes=31,
                                     early_stopping=True, validation_fraction=0.12, random_state=7)
p_gb = cross_val_predict(hgb, X, y, cv=SKF, method="predict_proba")[:, 1]
print(f"logistic (shipped)            CV AUC {auc:.3f}   Brier {brier_score_loss(y, p):.3f}")
print(f"gradient boosting (tabular)   CV AUC {roc_auc_score(y, p_gb):.3f}   Brier {brier_score_loss(y, p_gb):.3f}")
print(f"logistic + text TF-IDF        CV AUC {roc_auc_score(y, p_txt):.3f}")

svd = TruncatedSVD(48, random_state=7)
S = svd.fit_transform(T)
Xg = np.hstack([X.values, S])
hgb2 = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_leaf_nodes=31,
                                      early_stopping=True, validation_fraction=0.12, random_state=7)
p_gbt = cross_val_predict(hgb2, Xg, y, cv=SKF, method="predict_proba")[:, 1]
print(f"gradient boosting + text SVD  CV AUC {roc_auc_score(y, p_gbt):.3f}")
print("text variance explained by 48 SVD components:", round(float(svd.explained_variance_ratio_.sum()), 3))

print("\ncalibration (GBM, 10 bins): predicted vs observed")
for pr, ob, n in calib_bins(y, p_gb):
    print(f"  pred {pr:.2f}  obs {ob:.2f}  n={n}")
""")

code(r"""
dd = d.copy(); dd["p"] = p_gb
dd["age_band"] = pd.cut(dd["Age"], [-1, 3, 12, 36, 400], labels=["0-3 mo", "4-12 mo", "13-36 mo", "37+ mo"])
rows = []
for v, g in dd.groupby("age_band", observed=True):
    rows.append({"slice": str(v), "n": len(g), "fast_rate": round(float(g["fast"].mean()), 3),
                 "auc": round(float(roc_auc_score(g["fast"], g["p"])), 3)})
for v, g in dd.groupby("Health", observed=True):
    if len(g) >= 200:
        rows.append({"slice": f"health={v}", "n": len(g), "fast_rate": round(float(g["fast"].mean()), 3),
                     "auc": round(float(roc_auc_score(g["fast"], g["p"])), 3)})
print(pd.DataFrame(rows).to_string(index=False))

Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, stratify=y, random_state=7)
g = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.06, max_leaf_nodes=31,
                                   early_stopping=True, validation_fraction=0.12, random_state=7).fit(Xtr, ytr)
pi = permutation_importance(g, Xte, yte, scoring="roc_auc", n_repeats=2, random_state=7)
order = np.argsort(-pi.importances_mean)[:10]
print("\ntop permutation importance (holdout AUC drop):")
for i in order:
    print(f"  {X.columns[i]:22s} {pi.importances_mean[i]:+.4f}")
""")

md(r"""
**Verdict:** boosting buys +0.03 AUC over the logistic (0.672 vs 0.644) and text another +0.017 on
top of that (0.688 combined). The probabilities are well calibrated in the middle and under-confident
at the top. The error slices show the model is weakest on older animals (37+ months) and on the
`Health=2` minority — so the copilot's advice is framed per-field and never as a verdict on an animal.
None of the gains justify shipping a vocabulary + tree ensemble into a static page: the shipped
logistic keeps the $0/client-side property and the lift advice stays interpretable.
""")

md(r"""
## 2 · Pawpularity — the photo flags, and an honest negative result

9,912 photo records, each with 12 binary composition flags (`Face`, `Eyes`, `Blur`, …) and a
`Pawpularity` score derived from real page-view statistics (mean 38.0, sd 20.6). Ridge on the 12
flags only, 5-fold CV.
""")

code(r"""
PAW = PAW_CSV
if PAW is None or "Pawpularity" not in pd.read_csv(PAW, nrows=1).columns:
    cands = [c for c in glob.glob("data/*.csv") + glob.glob("/kaggle/input/**/*.csv", recursive=True)
             if "Pawpularity" in pd.read_csv(c, nrows=1).columns]
    PAW = cands[0] if cands else PAW
paw = pd.read_csv(PAW)
FLAGS = ["Subject Focus", "Eyes", "Face", "Near", "Action", "Accessory", "Group",
         "Collage", "Human", "Occlusion", "Info", "Blur"]
Xp = paw[FLAGS].astype(float); yp = paw["Pawpularity"].astype(float)
kf = KFold(5, shuffle=True, random_state=7)
pred = cross_val_predict(Ridge(alpha=1.0), Xp, yp, cv=kf)
rmse = math.sqrt(mean_squared_error(yp, pred))
base = math.sqrt(mean_squared_error(yp, np.full_like(yp, yp.mean())))
print("n", len(paw), "| mean", round(yp.mean(), 2), "| sd", round(yp.std(), 2))
print(f"flags ridge CV RMSE   {rmse:.3f}")
print(f"predict-the-mean RMSE {base:.3f}")
print(f"improvement           {100*(base-rmse)/base:.2f}%")
m = Ridge(alpha=1.0).fit(Xp, yp)
print("\nflag coefficients (points of Pawpularity when ON):")
print(pd.Series(m.coef_, index=FLAGS).sort_values(ascending=False).round(2).to_string())
print("\nbase rates:", paw[FLAGS].mean().round(2).to_dict())
""")

md(r"""
**Result: the flags carry essentially no signal** (CV RMSE 20.59 vs a 20.59 constant baseline; +0.03%).
The direction of the coefficients is sane — `Face` helps, `Blur` hurts — but the magnitudes are
noise. Pawpularity lives in the *image*, not in a 12-bit checklist.

**Product consequence:** the copilot does **not** score photos or give a "photo score". It uses the
dataset's base rates for one honest checklist line ("most high-view photos show a clear face") and
says nothing else. Reporting this negative result is the point: a model that doesn't work is not
shipped.
""")

md(r"""
## 3 · Funding — goal size, trained on real crowdfunding outcomes (CC BY 4.0)

The PetFinder starter data contains no donation outcomes, so goal sizing needs an external source.
The first candidate — Kickstarter 2017 — had to be **rejected**: its licence is CC BY-NC-SA 4.0
(non-commercial) and the competition FAQ only allows external data that permits commercial use.

We then found a finished-projects dump under a compliant licence:
**`ulrikthygepedersen/kickstarter-projects` — CC BY 4.0 (attribution, commercial use allowed)**.
After filtering: `State` in {Successful, Failed}, duration 1–120 days, launch year 2009–2023 →
**331,459 finished campaigns** (133,851 successful, 197,611 failed; 40.4% funded).

*Features* — only what exists **before** launch: goal size (log), campaign length in days, title
word count, top-12 category, top-8 country, launch month.
*Deliberately excluded* — `Pledged` and `Backers`: those are the outcome; including them would be
leakage.

*Why this matters for the product*: this is the model behind the "goal sizing" panel. Same 3-feature
logistic the browser ships (goal, days, title length; category/country/month fixed at a reference
profile), plus a gradient-boosting ceiling on the full feature set.
""")

code(r"""
ks = pd.read_csv(KS_CSV, usecols=["Name", "Category", "Country", "Launched", "Deadline", "Goal", "State"])
ks = ks[ks["State"].isin(["Successful", "Failed"])].copy()
ks["funded"] = (ks["State"] == "Successful").astype(int)
ln = pd.to_datetime(ks["Launched"], errors="coerce"); dl = pd.to_datetime(ks["Deadline"], errors="coerce")
ks["days"] = (dl - ln).dt.total_seconds() / 86400.0
ks["month"] = ln.dt.month; ks["year"] = ln.dt.year
ks["name_words"] = ks["Name"].fillna("").str.split().str.len()
ks = ks[(ks["days"] > 0) & (ks["days"] <= 120) & (ks["Goal"] > 0) & ks["year"].notna()]
ks = ks[(ks["year"] >= 2009) & (ks["year"] <= 2023)].copy()
ks["days"] = ks["days"].clip(1, 90); ks["name_words"] = ks["name_words"].clip(0, 30)
ks["log_goal"] = np.log(ks["Goal"].clip(1, 1e6))

top_cat = ks["Category"].value_counts().head(12).index.tolist()
top_cty = ks["Country"].value_counts().head(8).index.tolist()
Xk = pd.DataFrame(index=ks.index)
Xk["log_goal"] = ks["log_goal"].astype(float)
Xk["days"] = ks["days"].astype(float)
Xk["name_words"] = ks["name_words"].astype(float)
for c in top_cat:
    Xk["cat_" + c.replace(" ", "_").replace("&", "and")] = (ks["Category"] == c).astype(float)
for c in top_cty:
    Xk["cty_" + c.replace(" ", "_")] = (ks["Country"] == c).astype(float)
for mth in range(1, 13):
    if mth != 6:
        Xk[f"month_{mth}"] = (ks["month"] == mth).astype(float)
yk = ks["funded"].values

print(len(ks), "finished campaigns | funded rate", round(yk.mean(), 3),
      "| median goal $", int(ks["Goal"].median()), "| median days", int(ks["days"].median()))
print("\nby category:")
print(ks.groupby("Category")["funded"].agg(["mean", "count"]).sort_values("count", ascending=False).head(8).round(3).to_string())
""")

code(r"""
ksc = StandardScaler(); Xkz = ksc.fit_transform(Xk.values)
klog = LogisticRegression(max_iter=2000)
pk = cross_val_predict(klog, Xkz, yk, cv=SKF, method="predict_proba")[:, 1]
klog.fit(Xkz, yk)
kgb = HistGradientBoostingClassifier(max_iter=250, learning_rate=0.08, max_leaf_nodes=31,
                                     early_stopping=True, validation_fraction=0.1, random_state=7)
pk_gb = cross_val_predict(kgb, Xk.values, yk, cv=SKF, method="predict_proba")[:, 1]

print(f"logistic (shipped)    CV AUC {roc_auc_score(yk, pk):.3f}   Brier {brier_score_loss(yk, pk):.3f}")
print(f"gradient boosting     CV AUC {roc_auc_score(yk, pk_gb):.3f}   Brier {brier_score_loss(yk, pk_gb):.3f}")
print(f"baseline (funded rate {yk.mean():.2f} for everyone) Brier {brier_score_loss(yk, np.full(len(yk), yk.mean())):.3f}")
print("\nodds ratios per +1 SD on the continuous fields:")
w = klog.coef_[0]
for c in ["log_goal", "days", "name_words"]:
    print(f"  {c:12s} x{math.exp(w[Xk.columns.get_loc(c)]):.3f}")

qb = np.quantile(pk, np.linspace(0, 1, 11)); idx = np.digitize(pk, qb[1:-1])
print("\ncalibration (logistic, 10 bins): predicted vs observed")
for i in range(10):
    print(f"  pred {pk[idx==i].mean():.2f}  obs {yk[idx==i].mean():.2f}  n={int((idx==i).sum())}")
""")

code(r"""
gq = pd.qcut(ks["Goal"], 10, duplicates="drop")
tbl = ks.groupby(gq, observed=True)["funded"].agg(["mean", "count"])
print("funded rate by goal decile (real outcomes):")
for iv, r in tbl.iterrows():
    print(f"  ${iv.left:>9,.0f} - ${iv.right:>9,.0f}   funded {r['mean']:.1%}   n={int(r['count']):,}")

cols = list(Xk.columns)
mu, sd = ksc.mean_, ksc.scale_
# reference profile: June, United States, Film & Video, median title length
fixed = 0.0
for j, c in enumerate(cols):
    if c in ("log_goal", "days", "name_words"):
        continue
    xj = 1.0 if c in ("cty_United_States", "cat_Film_and_Video") else 0.0
    fixed += w[j] * (xj - mu[j]) / sd[j]
def p_funded(goal, days=30, name_words=None):
    nw = ks["name_words"].median() if name_words is None else name_words
    x = np.array([[np.log(goal), days, nw]])
    z = ((x - mu[:3]) / sd[:3] * w[:3]).sum() + klog.intercept_[0] + fixed
    return float(1 / (1 + np.exp(-z)))
for g in [200, 500, 1000, 1500, 3000, 5000, 10000]:
    print(f"  goal ${g:>7,}  ->  P(funded) {p_funded(g):.0%}")
""")

code(r"""
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
tbl["mean"].plot.bar(ax=ax[0], color="#0d9488")
ax[0].set_title("Funded rate by goal decile — 331,459 real campaigns")
ax[0].set_ylabel("share funded"); ax[0].tick_params(axis="x", rotation=45, labelsize=7)
goals = np.geomspace(100, 30000, 60)
ax[1].plot(goals, [p_funded(g) for g in goals], color="#0d9488", lw=2)
ax[1].set_xscale("log"); ax[1].set_xlabel("goal ($)"); ax[1].set_ylabel("P(funded)")
ax[1].set_title("Model: reference profile (US, Film & Video, 30 days, June)")
plt.tight_layout(); plt.show()

xs = [pk[idx == i].mean() for i in range(10)]; ys = [yk[idx == i].mean() for i in range(10)]
plt.figure(figsize=(4.5, 4.5)); plt.plot([0, 1], [0, 1], "--", color="grey")
plt.plot(xs, ys, "o-", color="#0d9488")
plt.xlabel("predicted P(funded)"); plt.ylabel("observed share"); plt.title("Calibration (5-fold OOF, logistic)")
plt.tight_layout(); plt.show()
""")

md(r"""
### What the funding model says — and its limits

- **Smaller asks fund far more often.** Bottom goal decile (under ~$670): 55.9% funded; $670–$1.5k:
  51%; above $40k: 15.6%. The shipped curve for the reference profile (US, Film & Video, 30 days,
  June) reads ~67% at $200, ~58% at $850, ~48% at $3.5k, ~38% at $14k — the copilot turns that into
  "at 40% odds the ask tops out near $X".
- **Goal size is the strongest single field** (logistic odds ratio x0.83 per +1 SD of log goal);
  duration and title length add a little. Category matters: Music 52.6% funded vs Technology 23.8%.
- **Honest limits.** Kickstarter is reward-crowdfunding, not a shelter appeal: it carries no field
  for urgency, medical need, or photos, and the audience is US-heavy. We therefore present the curve
  as a direction (smaller asks clear more often), not a promise, and a shelter with real donation
  history can recalibrate the same 3 coefficients in a minute.
- **Licence trail.** `ulrikthygepedersen/kickstarter-projects` (Kaggle) is CC BY 4.0 — attribution
  in the writeup; no non-commercial data is used anywhere in the submission.
""")

md(r"""
## 4 · What ships, and what it costs

`models.json` inside the repo holds the two shipped models as plain coefficients — the demo
recomputes `StandardScaler → dot product → sigmoid` in ~40 lines of JavaScript on the visitor's
browser. No server, no API keys, no per-campaign inference cost.

| Item | Monthly cost at 1,000 active users |
|---|---|
| Static hosting (GitHub Pages) | $0 |
| Model inference (client-side, 30 + 6 coefficients) | $0 |
| Campaign copy (template; optional local 9B LLM on the rescuer's own machine) | $0 |
| Payment processing (if a real processor is hooked up later) | ~2.9% + $0.30 per gift, paid by the processor's fee, not by PetFinder |

That is the Budget Deployment case: the whole system is a static page plus two small linear models.
""")

md(r"""
## 5 · The synthetic donor log (checkout / sponsor flows only)

The rules allow documented synthetic transaction logs for testing checkout and sponsor flows. The
demo's donate flow draws from a documented generator: `n ~ Poisson(6 + 4·urgent)` gifts per campaign,
gift `~ log-normal(median $45)`, 12% of gifts flagged `match` (challenge/sponsor), and a velocity
rule that flags more than 8 gifts from one IP in 60 s as automated. **It is never used for scoring or
forecast** — the two models above are.
""")

code(r"""
def simulate_donations(n_campaigns=400, seed=20261231):
    rng = np.random.default_rng(seed)
    rows = []
    for cid in range(n_campaigns):
        goal = float(np.exp(rng.normal(np.log(700), 0.5)))
        urgent = int(rng.binomial(1, 0.35))
        n = int(rng.poisson(6 + 4 * urgent))
        for _ in range(n):
            gift = float(np.exp(rng.normal(np.log(45), 0.7)) * (1 + 0.25 * urgent))
            rows.append({"campaign_id": cid, "amount": round(min(gift, goal), 2),
                         "kind": "match" if rng.random() < 0.12 else "gift"})
    return pd.DataFrame(rows)

ds = simulate_donations()
print("sandbox donation rows:", len(ds), "| total $", round(ds.amount.sum(), 2),
      "| match share", round((ds.kind == "match").mean(), 3))
print(ds.head(3).to_string(index=False))
""")

md(r"""
## 6 · Limitations (the honest part)

1. **Adoption ≠ donation.** Model 1 predicts adoption speed, used here as an attention proxy for a
   pet's profile. The copilot frames its output as "profile strength", not "will be adopted".
2. **Model 3 is real but from a different world.** Trained on 331,459 Kickstarter campaigns under a
   CC BY 4.0 licence (the CC BY-NC-SA 2017 set was rejected). Kickstarter is reward-crowdfunding and
   US-heavy, and has no urgency or photo field — so the goal curve is presented as a direction, not
   a promise.
3. **Photo flags do not predict appeal** (model 2) — so the product never scores photos from them.
4. **No live donation data exists** for small rescues in the starter datasets; the synthetic log is
   for sandbox checkout flows only, and the writeup says so.
5. **The text ablation stops at +0.03 AUC** — a transformer-based text model would likely add more
   but would break the $0 / client-side budget that is this entry's main claim.

## 7 · Files

- `copilot.py` — campaign copy (template or local Ollama `qwen3.5:9b`), tiers, posts, email, SMS
- `app.py` — local server: form → `/campaigns/<slug>.html`, JSON `POST /api/generate`
- `build_models.py` — the three models + `models.json` (same code as this notebook)
- `site/` — the public demo (client-side inference, static hosting, $0)
""")

nb = nbf.v4.new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
nb.metadata["language_info"] = {"name": "python"}

print("executing", len(cells), "cells ...")
NotebookClient(nb, timeout=1200, kernel_name="python3",
               resources={"metadata": {"path": HERE}}).execute()
nbf.write(nb, OUT)
print("wrote", OUT)
