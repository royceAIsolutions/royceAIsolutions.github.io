# PetFinder.my · AI Fur Good — Fur Good Copilot

Entry for **PetFinder.my — AI Fur Good** (Kaggle research hackathon, $50,000 pool, closes **Feb 28, 2027 23:59 UTC**).

**Live demo:** https://royceai.com/furgood/ (static, client-side models, $0/campaign)

A shelter or solo rescuer fills one form — a pet's facts and a few sentences — and gets a complete
fundraiser: campaign page, "where your gift goes" tiers, donor email, three share posts, an SMS, plus
two real-data models: a **profile-strength score with a ranked fix list** (adoption model) and a
**goal-size forecast** (crowdfunding model). Copy is polished by a local Ollama model when available
and falls back to templates — $0 marginal cost per campaign, no API keys.

```
build_models.py     trains the 3 models on the real datasets → models.json + figures/
make_notebook.py    builds + executes notebook/furgood_donation_drivers.ipynb
gen_site.py         renders site/index.html with the model weights inlined (the public demo)
copilot.py          copy generation (templates or local qwen3.5:9b), tiers, posts, email, SMS
app.py              local stdlib server: form → /campaigns/<slug>.html · JSON POST /api/generate
selftest.py         11 offline checks (escaping, tiers, HTTP form + API)
data/               pets.csv (14,993 adoption profiles) · pawpularity_train.csv (9,912) · ks_*.parquet (86,502)
writeup.md          the ≤1,500-word Kaggle writeup draft
```

## Models (measured, not promised)

| # | Model | Data | Metric | Baseline |
|---|---|---|---|---|
| 1 | Adoption lift (logistic) | PetFinder.my Adoption Prediction, 14,993 profiles | CV AUC **0.644** | 0.500 majority · 0.573 age |
| 1b | + description TF-IDF | same | CV AUC 0.674 | (not shipped) |
| 2 | Photo flags (ridge) | Pawpularity, 9,912 photos | CV RMSE 20.58 | 20.59 mean → **negative result, not shipped** |
| 3 | Goal sizing (logistic) | Kickstarter 2017, 86,502 campaigns | CV AUC **0.633**, Brier 0.208 | base rate 0.32 |

Synthetic donor log (documented in the notebook) drives the sandbox donate flow only — never scoring.

## Run

```bash
cd ~/.hermes/programs/petfinder-furgood
~/.hermes/venvs/furgood/bin/python build_models.py     # refit + models.json + figures/
~/.hermes/venvs/furgood/bin/python gen_site.py         # rebuild site/index.html
~/.hermes/venvs/furgood/bin/python make_notebook.py    # execute the Kaggle notebook
python3 selftest.py                                     # 11/11
python3 app.py --port 8787 --offline                    # local server demo
```

## Model notes (this host)

- `qwen3.5:9b` is a thinking model: send `"think": false` or the thinking block eats `num_predict`
  and the content comes back empty. `format: "json"` keeps parsing trivial. Cold load ~3 min;
  `build_campaign(..., use_model=True)` fails soft to the template copy. `keep_alive: "30m"`.

## Submission checklist

1. **Kaggle sign-in** — account is `royceAI` (SSO royce.d.koh@gmail.com). Sign-in needs the owner's
   passkey. Then Join Hackathon + accept rules.
2. **Identity verification** (Persona) — owner only; blocks everything.
3. Upload `notebook/furgood_donation_drivers.ipynb` as a public Kaggle notebook (needs Kaggle API token).
4. Writeup on Kaggle: paste `writeup.md`, attach notebook, demo link `https://royceai.com/furgood/`,
   repo link `https://github.com/royceAIsolutions/royceAIsolutions.github.io/tree/main/furgood/src`.
5. Media gallery: cover image + screenshots + ≤3 min video (not made yet).
