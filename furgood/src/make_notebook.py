#!/usr/bin/env python3
"""Build + execute the Kaggle notebook (furgood_donation_drivers.ipynb).

Self-contained: resolves the PetFinder starter data from /kaggle/input when run on
Kaggle, falls back to ./data locally, and downloads the external Kickstarter
outcomes (public HF mirror) when it is not present.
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
| 3 | How does the **goal size** change the odds of being funded? | Kickstarter 2017 outcomes, **86,502** campaigns | logistic regression, 5-fold CV | CV **AUC 0.633**, monotone goal-size effect |

The demo uses model 1 for the *profile strength* score and per-field fix list, and model 3 for the
*goal-size forecast* ("set $600, not $1,500"). Model 2 is reported honestly as a negative result —
the copilot does **not** pretend to score photos from flags it has no signal for.
A separately documented synthetic donation log (see the last section) drives the sandbox checkout
only; it is never used for scoring.

**Reproduce:** run all cells. PetFinder data comes from the competition dataset on Kaggle; the
Kickstarter parquet is fetched from its public mirror when absent.
""")

code(r"""
import os, json, math, glob, urllib.request, warnings
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.model_selection import StratifiedKFold, KFold, cross_val_predict
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, mean_squared_error, brier_score_loss
from sklearn.feature_extraction.text import TfidfVectorizer
from scipy.sparse import hstack

SKF = StratifiedKFold(5, shuffle=True, random_state=7)

def find_file(names):
    for root in ["/kaggle/input/petfinder-ai-fur-good", "/kaggle/input",
                 "/kaggle/input/petfinder-adoption-prediction", "data", "."]:
        for n in names:
            hits = glob.glob(os.path.join(root, "**", n), recursive=True)
            if hits:
                return hits[0]
    return None

PET_CSV = find_file(["train.csv", "pets.csv"])
PAW_CSV = find_file(["pawpularity_train.csv", "train.csv"])  # resolved below if ambiguous
print("adoption csv:", PET_CSV)
print("pawpularity csv:", PAW_CSV)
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
## 3 · Funding — how goal size changes the odds of reaching it

The starter datasets have no donation outcomes, so the goal-size model is trained on **real
crowdfunding outcomes from an external public dataset**: Kickstarter 2017, 86,502 campaigns,
32.0% funded (`final_status`). Features: goal (log), campaign length, description length, keyword
count, US, communication flag. Crowdfunding is not charity — the *level* of the probability is a
proxy, the *monotone shape* in goal size is the transferable part, and that is how the copilot
reads it.
""")

code(r"""
KS_TRAIN = find_file(["ks_train.parquet"])
KS_VAL = find_file(["ks_val.parquet"])
HF = "https://huggingface.co/datasets/james-burton/kick_starter_funding/resolve/main/data/"
if KS_TRAIN is None:
    os.makedirs("data", exist_ok=True)
    for name in ["train-00000-of-00001-632ebe8ff673a943.parquet",
                 "validation-00000-of-00001-93b6b7361fddedad.parquet"]:
        dst = os.path.join("data", "ks_" + ("train" if "train" in name else "val") + ".parquet")
        if not os.path.exists(dst):
            urllib.request.urlretrieve(HF + name, dst)
    KS_TRAIN, KS_VAL = [find_file(["ks_train.parquet"]), find_file(["ks_val.parquet"])]
if KS_VAL is None:
    KS_VAL = KS_TRAIN

ks = pd.concat([pd.read_parquet(KS_TRAIN), pd.read_parquet(KS_VAL)], ignore_index=True)
ks = ks.drop_duplicates(subset=["name", "created_at"])
ks["dur_days"] = ((ks["deadline"] - ks["created_at"]) / 86400).clip(1, 90)
Xk = pd.DataFrame({
    "log_goal": np.log1p(ks["goal"].clip(0, 1e7)),
    "dur_days": ks["dur_days"],
    "log_desc": np.log1p(ks["desc"].fillna("").str.len()),
    "kw_n": ks["keywords"].fillna("").apply(lambda s: len(str(s).split())).clip(0, 30),
    "us": (ks["country"] == "US").astype(float),
    "nocomm": ks["disable_communication"].astype(float),
}).astype(float)
yk = ks["final_status"].astype(int).values

km = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
pk = cross_val_predict(km, Xk, yk, cv=SKF, method="predict_proba")[:, 1]
print("n", len(ks), "| funded share", round(yk.mean(), 3),
      "| CV AUC", round(roc_auc_score(yk, pk), 3),
      "| Brier", round(brier_score_loss(yk, pk), 3))
km.fit(Xk, yk)
print("\nodds ratios per +1 SD:")
print(pd.Series(np.exp(km.named_steps["logisticregression"].coef_[0]),
                index=Xk.columns).round(3).to_string())
""")

code(r"""
bins = pd.qcut(ks["goal"], 8, duplicates="drop")
tbl = ks.groupby(bins)["final_status"].agg(["mean", "count"])
print("real funded rate by goal band:")
for iv, r in tbl.iterrows():
    print(f"  ${iv.left:>9,.0f} - ${iv.right:>10,.0f}   funded {r['mean']:.1%}   n={int(r['count'])}")

# model P(funded) at a fixed campaign profile, across goal sizes
sc, lr = km.named_steps["standardscaler"], km.named_steps["logisticregression"]
def p_funded(goal, days=21, desc_len=400, kw=5, us=1.0):
    x = np.array([[np.log1p(goal), days, np.log1p(desc_len), kw, us, 0.0]])
    z = (sc.transform(x) @ lr.coef_[0]) + lr.intercept_[0]
    return float(1 / (1 + np.exp(-z)))
for g in [300, 600, 1000, 1500, 3000, 5000, 10000]:
    print(f"  goal ${g:>6,}  ->  P(funded) {p_funded(g):.0%}")
""")

code(r"""
fig, ax = plt.subplots(1, 2, figsize=(11, 4))
tbl["mean"].plot.bar(ax=ax[0], color="#0d9488")
ax[0].set_title("Real funded rate by goal band (86,502 campaigns)")
ax[0].set_ylabel("share funded"); ax[0].tick_params(axis="x", rotation=45, labelsize=7)
goals = np.geomspace(200, 10000, 60)
ax[1].plot(goals, [p_funded(g) for g in goals], color="#0d9488", lw=2)
ax[1].set_xscale("log"); ax[1].set_xlabel("goal ($)"); ax[1].set_ylabel("P(funded)")
ax[1].set_title("Model: same campaign, different goal")
plt.tight_layout(); plt.show()

# calibration
qb = np.quantile(pk, np.linspace(0, 1, 11)); idx = np.digitize(pk, qb[1:-1])
xs = [pk[idx == i].mean() for i in range(10)]; ys = [yk[idx == i].mean() for i in range(10)]
plt.figure(figsize=(4.5, 4.5)); plt.plot([0, 1], [0, 1], "--", color="grey")
plt.plot(xs, ys, "o-", color="#0d9488")
plt.xlabel("predicted P(funded)"); plt.ylabel("observed share"); plt.title("Calibration (5-fold OOF)")
plt.tight_layout(); plt.show()
""")

md(r"""
### What the funding model says

- **Goal size is the one lever the model is confident about**: real funded rate runs from ~46% for
  the smallest goal band down to ~16% for the largest, and the fitted curve says the same thing
  smoothly ($300 → 65%, $1,500 → 38%, $5,000 → 27% at a reference profile).
- **AUC 0.633 is modest.** Campaign length, description length and country add little — most of the
  outcome is not in these fields. The copilot therefore shows the goal-size *recommendation* and the
  expected probability, and says plainly that it is a benchmark-calibrated proxy, not a promise.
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
2. **Kickstarter ≠ charity.** Model 3 is calibrated on crowdfunding outcomes. The goal-size curve's
   *shape* transfers; the absolute probability is a benchmark and is labelled as such in the demo.
3. **Photo flags do not predict appeal** (model 2) — so the product never scores photos from them.
4. **No live donation data exists** for small rescues in the starter datasets; the synthetic log is
   for flows only, and the writeup says so.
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
