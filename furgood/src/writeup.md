# Fur Good Copilot — a $0 fundraising system for shelters and solo rescuers

**PetFinder.my · AI Fur Good** · live demo: https://royceai.com/furgood/ · candidate notebook: `furgood_donation_drivers.ipynb` · source: https://github.com/royceAIsolutions/royceAIsolutions.github.io/tree/main/furgood/src

A rescuer with no marketing budget has ten minutes to write a fundraising post. Which parts of that post actually change the outcome, and by how much? Fur Good Copilot answers that with two models, then builds the whole fundraiser — page, gift tiers, donor email, social posts, SMS — in the browser, at **$0 per campaign**.

---

## 1. The system

A rescuer fills one short form: name, species, age, sex, city, a few sentences about what happened, the goal, the deadline, and the fields that matter (vaccination, deworming, sterilisation, health, fee, photo count). The tool returns:

1. **A campaign page** — headline, summary, story, "where your gift goes" tiers, a donate flow.
2. **A profile-strength score** from the adoption model (0–100%, compared to the 23% dataset average) with a **ranked fix list** — flip one field, see the odds move.
3. **A goal-size forecast** from the crowdfunding model — "at $1,500 you have a 35% chance of reaching it; the ask tops out near $700 at 40% odds" — with a draggable goal slider over the curve.
4. **A share kit** — three social posts, a donor email, an SMS.
5. **A sandbox donate flow** — click a tier, see processing fee, sponsor match and net payout land in a ledger.

Everything except the optional copy polish runs client-side: the models are 35 coefficients shipped in `models.json` and evaluated in 40 lines of JavaScript. No server, no API key, no per-campaign cost. Copy polish is available locally via a small Ollama model (`qwen3.5:9b`) and fails soft to templates.

**Abuse guards.** Campaign generation is rate-limited (10/min per browser), duplicate stories are flagged client-side, and the sandbox donation flow blocks more than 8 gifts per minute from one session as automated traffic. In a hosted deployment the same rule is a per-IP counter; it exists so a scraper cannot inflate a campaign or farm sponsor matches.

---

## 2. The data science (all in the notebook)

### 2.1 Adoption lift — which profile fields predict a fast adoption

**Data:** PetFinder.my Adoption Prediction, **14,993 real profiles** (fee, vaccination/deworming/sterilisation status, health, photos, description, adoption speed).

**Target:** `AdoptionSpeed` 0–1 ("adopted within ~1 month") — 23.3% of profiles.

**Model:** logistic regression on the fields a rescuer fills in, one-hot categoricals, standardised numerics, **5-fold stratified CV**.

| Model | CV AUC |
|---|---|
| Profile fields (shipped) | **0.644** |
| + description TF-IDF | 0.674 |
| Age only | 0.573 |
| Photo count only | 0.496 |
| Majority class | 0.500 |

The shipped model is the 29-coefficient profile version: the TF-IDF text model adds 0.03 AUC but needs a vocabulary file and a server. The copilot converts coefficients into a fix list, e.g. *mark sterilised: yes*, *mark vaccinated: yes*, *fee $0*, *list health as healthy*, each with the predicted point change.

**Honest error analysis.** The effect is modest and signs surprised us: controlling for other fields, more photos and longer descriptions have *negative* coefficients (long descriptions are what already-unpopular listings do). The tool therefore never says "write more" or "add photos"; it only recommends fields with positive lift, and the copy calls the score "a nudge, not a promise".

### 2.2 Photo appeal — a negative result we chose to report

**Data:** PetFinder.my Pawpularity, **9,912 photo records** with 12 binary composition flags and a Pawpularity score derived from page-view statistics (mean 38.0, sd 20.6).

**Model:** ridge on the 12 flags, 5-fold CV.

| Model | CV RMSE |
|---|---|
| 12 flags | 20.58 |
| Predict the mean | 20.59 |

The flags carry essentially no signal (+0.03%). The coefficient directions are sane (`Face` +, `Blur` −) but the magnitudes are noise: Pawpularity lives in the image, not in a 12-bit checklist.

**Product consequence:** the copilot does **not** score photos. It prints the base rates ("90% of high-view photos show a clear face") and says so. A model that does not work is not shipped.

### 2.3 Goal sizing — how much to ask for (documented synthetic process)

**Data:** the starter datasets contain no donation outcomes, and the obvious external candidate,
Kickstarter 2017, was **rejected**: its licence is CC BY-NC-SA 4.0 (non-commercial) and the
competition FAQ only permits external data that allows commercial use. Model 3 therefore runs on a
**documented synthetic donor process** — allowed by the rules when the writeup shows how the data is
used and how results are produced.

Every assumption is in the notebook: visits rise with urgency (+35%) and photos, conversion falls
with goal size, gifts are log-normal around a **$52 median**; 8,000 simulated campaigns, 34.7%
funded. A logistic fit on (goal, days, story length, photos, urgency, verified rescuer, tiers) gets
**5-fold CV AUC 0.894, Brier 0.125** — which only says the fit recovers the assumptions written
down. At a reference profile the curve gives $600 → ~85%, $1,500 → ~25%, $5,000 → ~2%.

**Honest framing:** a budgeting calculator, labelled as such in the demo ("at 40% odds the ask tops
out near $1,150"), not a forecast. A shelter with real donation history can recalibrate the seven
coefficients from it in a minute.

### 2.4 The synthetic donation log

The sandbox donate flow uses the same donor generator as model 3, plus a 12% sponsor-match flag and a velocity rule (8 gifts/minute per session = flagged). It is a test harness for checkout and sponsor flows, not evidence about the world.

---

## 3. Who pays, and how money reaches the rescuer

- **Donors** give through the campaign page (sandbox checkout in the demo; a real deployment plugs a processor into the same button, e.g. Stripe Payment Links).
- **Platform fee: $0.** The system costs nothing to run, so PetFinder.my does not need to take a cut.
- **Processing fee** (~2.9% + $0.30 per gift) comes out of the gift and is shown in the ledger.
- **Sponsor match** — a local business can match a campaign's next N gifts; the ledger marks matched gifts separately so payout reconciliation is trivial.
- **Payout** — the ledger sums net gifts per campaign; the rescuer or shelter receives that amount (bank transfer in a real deployment; simulated here).

---

## 4. Cost per 1,000 active users versus expected funds raised

| Line item | Monthly cost at 1,000 active users |
|---|---|
| Hosting (static GitHub Pages) | **$0** |
| Model inference (35 coefficients, client-side) | **$0** |
| Copy polish (optional local 9B model) | **$0** |
| Total | **$0** |

Against a benchmark expectation: 1,000 active campaign pages × a conservative 3% donor conversion at a median gift of $45 ≈ **$1,350 raised per cycle at $0 cost**. Even at 10× the usage the bill stays $0 until a payment processor is added, and its fee is paid by the gift, not by the platform. That is the Budget Deployment claim: the whole system is a static page and two small linear models.

---

## 5. Validation summary

| Model | n | Metric | Baseline |
|---|---|---|---|
| Adoption lift | 14,993 | CV AUC 0.644 | 0.500 majority / 0.573 age |
| Adoption + text | 14,993 | CV AUC 0.674 | — |
| Photo flags | 9,912 | CV RMSE 20.58 | 20.59 mean |
| Goal sizing (synthetic) | 8,000 | CV AUC 0.894, Brier 0.125 | 0.35 base rate — recovers stated assumptions |

---

## 6. Limitations

1. Adoption ≠ donation: model 1 predicts adoption speed, used as a profile-strength proxy.
2. Model 3 is a stated assumption, not evidence: Kickstarter 2017 was rejected for its non-commercial licence, so the goal curve comes from our documented synthetic donor process.
3. Photo flags do not predict appeal — reported, not shipped.
4. No real donation outcomes exist in the starter data; the synthetic donor process is documented line by line in the notebook.
5. The text ablation stops at +0.03 AUC; a transformer text model would cost more than the $0 budget allows.
