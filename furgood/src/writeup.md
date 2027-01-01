# Fur Good Copilot — a $0 fundraising system for shelters and solo rescuers

**PetFinder.my · AI Fur Good** · live demo: https://royceai.com/furgood/ · notebook: `furgood_donation_drivers.ipynb` · source: https://github.com/royceAIsolutions/royceAIsolutions.github.io/tree/main/furgood/src

A rescuer with no marketing budget has ten minutes to write a fundraising post. Which parts of that post actually change the outcome, and by how much? Fur Good Copilot answers that with three models — two real PetFinder datasets and 870,700 real donation outcomes — then builds the whole fundraiser in the browser at **$0 per campaign**.

---

## 1. The system

A rescuer fills one short form: name, species, age, sex, city, a few sentences about what happened, the goal, the deadline, and the fields that matter (vaccination, deworming, sterilisation, health, fee, photo count). The tool returns:

1. **A campaign page** — headline, summary, story, "where your gift goes" tiers and a donate flow.
2. **A profile-strength score** from the adoption model (0–100%, against the 23% dataset average) with a **ranked fix list** — flip one field, watch the odds move.
3. **Goal sizing** from the donation model — "at $1,500 in 21 days you have a 50% chance; the 40%-odds ask tops out near $2,200" — with a draggable goal slider over the curve.
4. **A share kit** — three social posts, a donor email, an SMS.
5. **A sandbox donate flow** — click a tier, see processing fee, sponsor match and net payout land in a ledger.

Everything except optional copy polish runs client-side: the models are ~40 coefficients in `models.json`, evaluated in 40 lines of JavaScript — no server, no API key, no per-campaign cost. Copy polish runs a local Ollama model (`qwen3.5:9b`) and fails soft to templates.

**Abuse guards.** Generation is rate-limited (10/min per browser), duplicate stories are flagged client-side, and the sandbox flow blocks more than 8 gifts a minute per session as automated traffic (a per-IP counter in a hosted deployment).

---

## 2. The data science (all in the notebook)

### 2.1 Adoption lift — which profile fields predict a fast adoption

**Data:** PetFinder.my Adoption Prediction, **14,993 real profiles**. **Target:** adopted within ~1 month (`AdoptionSpeed` 0–1) — 23.3% of profiles. **Model:** logistic regression on the fields a rescuer fills in, one-hot categoricals, standardised numerics, **5-fold stratified CV**.

| Model | CV AUC | Brier |
|---|---|---|
| Profile fields (shipped, 29 coefficients) | **0.644** | 0.171 |
| Gradient boosting, same fields | 0.672 | 0.167 |
| Logistic + description TF-IDF | 0.675 | — |
| Gradient boosting + text (TF-IDF → 48 SVD) | **0.688** | — |
| Age only | 0.573 | — |
| Photo count only | 0.496 | — |
| Majority class | 0.500 | — |

Bootstrap 95% CI on the shipped AUC: **0.633–0.653**; top-decile precision 40% (1.7× the 23% base rate).

The shipped model is the interpretable logistic: the TF-IDF text model and the tree ensemble add 0.03–0.04 AUC but need a vocabulary file or a tree ensemble in the page. The copilot converts coefficients into a fix list — *mark sterilised: yes*, *mark vaccinated: yes*, *fee $0*, *list health as healthy* — each with its predicted point change.

**Error analysis.** Calibration is close to the diagonal in the mid range (out-of-fold deciles: predicted 0.20 → observed 0.19; 0.42 → 0.41) and slightly under-confident at the top. Slices: AUC 0.66 for kittens (0–3 mo) and 0.67 for 13–36 mo, **0.61 for 37+ months** and **0.56 for the Health=2 minority (n=481)** — so the tool never gives a verdict on an animal, only per-field advice. Permutation importance on a holdout puts **age** first (AUC drop 0.058), then species, sterilisation, litter size, photos. Signs that surprised us: controlling for other fields, photo count and description length have *negative* coefficients — long descriptions are what already-unpopular listings do — so the tool never says "write more".

### 2.2 Photo appeal — a negative result we chose to report

**Data:** PetFinder.my Pawpularity, **9,912 photo records**, 12 binary composition flags, Pawpularity score from page views (mean 38.0, sd 20.6). **Model:** ridge on the flags, 5-fold CV.

| Model | CV RMSE |
|---|---|
| 12 flags | 20.58 |
| Predict the mean | 20.59 |

The flags carry essentially no signal (+0.03%). **Product consequence:** the copilot does **not** score photos; it prints the base rates and says so. A model that does not work is not shipped.

### 2.3 Goal sizing — trained on real donation outcomes (DonorsChoose, CC0)

The starter data has no donation outcomes. Kickstarter 2017 was **rejected** (CC BY-NC-SA 4.0, non-commercial). Kickstarter projects CC BY 4.0 (331,459 campaigns) is the cross-domain check (CV AUC **0.690**). The shipped model uses **DonorsChoose** (`hanselhansel/donorschoose`, **CC0**) — a pure donation outcome, Fully Funded vs Expired: after filtering, **870,700 projects, 77.1% fully funded**.

*Features* — only what exists at posting: **cost (log), teacher's project count, title words, essay length (log), category, grade level, resource type, school metro type, school free-lunch share, state**. Nothing downstream of donations.

| Model | CV AUC | Brier |
|---|---|---|
| Logistic (shipped curve) | **0.721** | 0.158 |
| Gradient boosting ceiling | 0.731 | 0.155 |
| Base rate for everyone | 0.500 | 0.176 |

Bootstrap 95% CI on the shipped AUC: **0.718–0.723**; top-decile precision 96%.

**What it says.** Fully-funded share by cost decile: **95.1% under $218, 78.8% at $445–$513, 65.8% at $980–$1,440, 52.9% above $1,440**. Cost dominates (odds ×0.50 per +1 SD of log cost); essay length adds a little (×1.11). The shipped curve (PreK-2 literacy supplies, suburban California) reads 96% at $50, 71% at $600, 43% at $2,000, 18% at $6,800 — "at 40% odds the ask tops out near $2,200".

**Honest limits.** Classroom projects are not a shelter appeal (US schools only, no urgency field). The curve is a direction, not a promise.

### 2.4 The synthetic donation log (sandbox only)

The donate flow uses a documented synthetic log plus a 12% sponsor-match flag and an 8-gifts/minute velocity rule. It tests checkout and sponsor flows; it is never used for scoring.

---

## 3. Who pays, and how money reaches the rescuer

- **Donors** give through the campaign page (sandbox in the demo; a hosted deployment plugs a payment processor into the same button).
- **Platform fee: $0.** The system costs nothing to run, so PetFinder.my does not need to take a cut.
- **Processing fee** (~2.9% + $0.30 per gift) comes out of the gift and is shown in the ledger — a $25 gift nets $23.97.
- **Sponsor match** — a local business can match the next N gifts; matched gifts are marked separately so payout reconciliation is trivial.
- **Payout** — the ledger sums net gifts per campaign; the rescuer or shelter receives that amount.
- **Pilot** — the intended route is through PetFinder.my's own channels (per the rules we do not contact shelters directly): a 30-day pilot with 20 campaign pages, measured on gifts per page, median gift, time-to-page and donut-recovery rate.

---

## 4. Cost per 1,000 active users versus funds raised

| Line item | Monthly cost at 1,000 active users |
|---|---|
| Hosting (static GitHub Pages) | **$0** |
| Model inference (~40 coefficients, client-side) | **$0** |
| Copy polish (optional local 9B model) | **$0** |
| Total | **$0** |

At 1,000 active pages × a conservative 3% donor conversion × median gift $45 ≈ **$1,350 raised per cycle at $0 cost**. The bill stays $0 at 10× usage until a processor is added, and its fee is paid by the gift. That is the Budget Deployment claim: a static page and two small linear models.

---

## 5. Validation summary

| Model | n | Metric | Baseline |
|---|---|---|---|
| Adoption lift (shipped) | 14,993 | CV AUC 0.644 | 0.500 majority / 0.573 age |
| Adoption GBM / GBM+text | 14,993 | CV AUC 0.672 / 0.688 | — |
| Photo flags | 9,912 | CV RMSE 20.58 | 20.59 mean |
| Goal sizing (DonorsChoose CC0) | 870,700 | CV AUC 0.721, Brier 0.158 | 0.500 AUC / 0.176 Brier |
| Goal sizing cross-check (Kickstarter CC BY 4.0) | 331,459 | CV AUC 0.690, Brier 0.215 | — |

---

## 6. Limitations, ethics and licences

1. Adoption ≠ donation: model 1 predicts adoption speed, used as a profile-strength proxy.
2. Model 3 is real donation data but from a different world (US classroom projects, no urgency field); presented as direction.
3. Photo flags do not predict appeal — reported, not shipped.
4. No real donation outcomes exist in the starter data; the synthetic log covers sandbox flows only.
5. Text stops at +0.03 AUC; a transformer would cost more than the $0 budget allows.
6. **Licences:** PetFinder.my starter datasets per competition terms; DonorsChoose `hanselhansel/donorschoose` CC0 public domain (shipped); Kickstarter `ulrikthygepedersen/kickstarter-projects` CC BY 4.0 (cross-check only, attribution given); everything else our own code, no paid API keys, no non-commercial data anywhere.
