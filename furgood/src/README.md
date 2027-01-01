# PetFinder.my · AI Fur Good — Fur Good Copilot

Entry for **PetFinder.my — AI Fur Good** (Kaggle research hackathon, $50,000 pool, closes **Feb 28, 2027 23:59 UTC**).

**Live demo:** https://royceai.com/furgood/ (static, client-side models, $0/campaign)

A shelter or solo rescuer fills one form — a pet's facts and a few sentences — and gets a complete
fundraiser: campaign page, "where your gift goes" tiers, donor email, three share posts, an SMS, plus
two models: a **profile-strength score with a ranked fix list** (adoption model, real PetFinder data)
and a **goal-size model** trained on 870,700 real DonorsChoose classroom-funding projects (CC0),
with a Kickstarter CC BY 4.0 cross-check. Copy is polished by a local Ollama model when available
and falls back to templates — $0 marginal cost per campaign, no API keys.

```
build_models_v3.py  trains the shipped goal model (DonorsChoose, CC0, 870,700 projects) → models.json
build_models_v2.py  adoption GBM/text + Kickstarter cross-check (cross-domain: CV AUC 0.690)
build_models.py     the original v1 trainer (kept for provenance)
make_notebook.py    builds + executes notebook/furgood_donation_drivers.ipynb
gen_site.py         renders site/index.html with the model weights inlined (the public demo)
copilot.py          copy generation (templates or local qwen3.5:9b), tiers, posts, email, SMS
app.py              local stdlib server: form → /campaigns/<slug>.html · JSON POST /api/generate
selftest.py         11 offline checks (escaping, tiers, HTTP form + API)
data/               pets.csv (14,993) · pawpularity_train.csv (9,912) · dc_cc0/ (DonorsChoose CC0, 1.3M) · ks_ccby/ (Kickstarter CC BY 4.0, 331k cross-check)
writeup.md          the ≤1,500-word Kaggle writeup draft
```

## Models (measured, not promised)

| # | Model | Data | Metric | Baseline |
|---|---|---|---|---|
| 1 | Adoption lift (logistic) | PetFinder.my Adoption Prediction, 14,993 profiles | CV AUC **0.644** | 0.500 majority · 0.573 age |
| 1b | + description TF-IDF | same | CV AUC 0.675 | (not shipped) |
| 1c | Gradient boosting / GBM+text (ceiling) | same | CV AUC 0.672 / **0.688** | reported, not shipped |
| 2 | Photo flags (ridge) | Pawpularity, 9,912 photos | CV RMSE 20.58 | 20.59 mean → **negative result, not shipped** |
| 3 | Goal sizing (logistic, **real donations**) | DonorsChoose CC0, 870,700 projects | CV AUC **0.721**, Brier 0.158 | 0.500 AUC · 0.176 Brier · GBM ceiling 0.731 |
| 3b | Cross-domain check | Kickstarter CC BY 4.0, 331,459 campaigns | CV AUC 0.690 | GBM ceiling 0.727 |

Synthetic donor log (documented in the notebook) drives the sandbox donate flow only — never scoring.

## Run

```bash
cd ~/.hermes/programs/petfinder-furgood
~/.hermes/venvs/furgood/bin/python build_models_v2.py # refit + models.json + models_report.json
~/.hermes/venvs/furgood/bin/python gen_site.py         # rebuild site/index.html
~/.hermes/venvs/furgood/bin/python make_notebook.py    # execute the Kaggle notebook
python3 selftest.py                                     # 11/11
python3 app.py --port 8787 --offline                    # local server demo
```

## Model notes (this host)

- `qwen3.5:9b` is a thinking model: send `"think": false` or the thinking block eats `num_predict`
  and the content comes back empty. `format: "json"` keeps parsing trivial. Cold load ~3 min;
  `build_campaign(..., use_model=True)` fails soft to the template copy. `keep_alive: "30m"`.

## Kaggle account (one command)

```bash
kaggle-setup status     # where the account stands
kaggle-setup all        # freehandle → register Royceai on royceaisolutions@gmail.com → join → token → upload
```

`kaggle-setup` drives the Chrome CDP lane 9231 (Google session = royceaisolutions@gmail.com);
`freehandle` uses the 9472 lane (royce.d.koh Google session) + recaptcha_click.py to delete the stale
account. Done: deleted, registered `royceai`, joined the hackathon, API token saved. Open gates:
phone verify (blocks kernels/push 403) and Persona identity verify (blocks submitting).

## Submission checklist

1. **Phone verification** — owner only; unblocks `kaggle-setup upload` (403 until then).
2. **Identity verification** (Persona) — owner only; blocks submitting.
3. Upload `notebook/furgood_donation_drivers.ipynb` as a public Kaggle notebook (`kaggle-setup upload`;
   metadata attaches `ulrikthygepedersen/kickstarter-projects` as a dataset source).
4. Writeup on Kaggle: paste `writeup.md`, attach notebook, demo link `https://royceai.com/furgood/`,
   repo link `https://github.com/royceAIsolutions/royceAIsolutions.github.io/tree/main/furgood/src`.
5. Media gallery: video `media/walkthrough.mp4` (1:32, page-only capture, narrated) + cover image.
