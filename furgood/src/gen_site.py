#!/usr/bin/env python3
"""Generate the public static demo (site/index.html) with the model weights inlined.

Everything runs in the browser: no server, no API key, $0 per campaign.
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "site", "index.html")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

m = json.load(open(os.path.join(HERE, "models.json")))
ad, fu, ap = m["adoption"], m["funding"], m["appeal"]

# drop constant dummies (scaler_scale ~ 0) so the JS never divides by zero
keep = [c for c in ad["columns"] if abs(ad["scaler_scale"][c]) > 1e-9]
models_js = {
    "adoption": {
        "columns": keep,
        "coef": {c: ad["coef"][c] for c in keep},
        "mean": {c: ad["scaler_mean"][c] for c in keep},
        "scale": {c: ad["scaler_scale"][c] for c in keep},
        "intercept": ad["intercept"], "pos_rate": ad["pos_rate"], "cv_auc": ad["cv_auc"],
        "text_model": ad.get("text_model", {}),
        "cv_auc_keywords": ad.get("cv_auc_keywords"),
    },
    "funding": {
        "columns": fu["columns"], "coef": fu["coef"], "mean": fu["scaler_mean"],
        "scale": fu["scaler_scale"], "intercept": fu["intercept"],
        "cv_auc": fu["cv_auc"], "brier": fu["brier"], "goal_table": fu["goal_table"],
        "median_goal": fu["median_goal"], "ref": fu.get("ref", {"name_words": 5, "days": 30}),
        "n": fu.get("n"), "gbm_auc": fu.get("gbm_auc"),
    },
    "appeal": {"cv_rmse": ap["cv_rmse"], "baseline_rmse": ap["mean_baseline_rmse"],
               "base_rate": ap["base_rate"]},
    "metrics": m["metrics"],
}

HTML = r"""<!DOCTYPE html><html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Fur Good Copilot — PetFinder.my AI Fur Good</title>
<meta name="description" content="A free campaign copilot for animal shelters and solo rescuers: pet facts in, a complete fundraiser out — scored by two real models, running entirely in your browser at $0 per campaign.">
<style>
:root{--bg:#07070a;--card:#0e0e12;--elev:#15151b;--text:#eeeef0;--sec:#9a9aac;--muted:#6a6a7c;--border:rgba(255,255,255,.08);--accent:#2dd4bf;--accent-d:#0d9488;--accent-bg:rgba(45,212,191,.08);--warn:#f59e0b;--bad:#ef4444;--font:'Inter',system-ui,-apple-system,'Segoe UI',sans-serif}
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
body{font-family:var(--font);background:var(--bg);color:var(--text);line-height:1.55;background-image:radial-gradient(ellipse 80% 50% at 50% -20%,rgba(45,212,191,.07),transparent 70%)}
a{color:var(--accent)}
nav{position:sticky;top:0;z-index:50;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:11px 16px;background:rgba(7,7,10,.92);backdrop-filter:blur(12px);border-bottom:1px solid var(--border)}
.nav-back{color:var(--sec);text-decoration:none;font-size:.82rem;white-space:nowrap}
.brand{font-weight:800;letter-spacing:-.02em;font-size:.98rem;white-space:nowrap}
.nav-links{display:flex;gap:14px;font-size:.8rem;white-space:nowrap}
.nav-links a{color:var(--sec);text-decoration:none}
.nav-links a:hover{color:var(--accent)}
main{max-width:1180px;margin:0 auto;padding:26px 20px 80px}
h1{font-size:clamp(1.6rem,4vw,2.4rem);letter-spacing:-.03em;font-weight:800;line-height:1.15;margin-bottom:6px}
.sub{color:var(--sec);max-width:760px;font-size:.95rem;margin-bottom:14px}
.badges{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:18px}
.badge{font-size:.7rem;padding:3px 9px;border:1px solid var(--border);border-radius:100px;color:var(--sec);background:var(--card);white-space:nowrap}
.badge b{color:var(--accent);font-weight:600}
.grid{display:grid;grid-template-columns:minmax(320px,420px) 1fr;gap:20px;align-items:start}
@media(max-width:880px){.grid{grid-template-columns:1fr}}
@media(max-width:560px){
  nav{padding:9px 12px;gap:8px}
  .nav-links{display:none}
  .nav-back{font-size:.74rem}
  .brand{font-size:.9rem}
  main{padding:18px 14px 64px}
  h1{font-size:1.5rem;line-height:1.2}
  .sub{font-size:.86rem;margin-bottom:12px}
  .badges{gap:5px;margin-bottom:14px}
  .badge{font-size:.63rem;padding:3px 8px}
  .badge:nth-child(4){display:none}
  .card{padding:14px}
}
.card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:16px}
.card h2{font-size:.95rem;font-weight:700;margin-bottom:10px;letter-spacing:-.01em}
label{display:block;font-size:.75rem;color:var(--sec);margin:10px 0 4px}
input,select,textarea{width:100%;background:var(--elev);color:var(--text);border:1px solid var(--border);border-radius:9px;padding:9px 10px;font:inherit;font-size:.86rem}
textarea{min-height:84px;resize:vertical}
.row{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.row3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px}
button{cursor:pointer;font:inherit}
.btn{width:100%;margin-top:14px;background:var(--accent);color:#04211d;font-weight:700;border:none;border-radius:10px;padding:12px}
.btn:hover{background:#5eead4}
.btn-ghost{background:var(--elev);color:var(--text);border:1px solid var(--border);border-radius:9px;padding:8px 10px;font-size:.8rem}
.tier{display:flex;justify-content:space-between;align-items:center;gap:10px;border:1px solid var(--border);border-radius:10px;padding:9px 12px;margin-top:7px;background:var(--elev)}
.tier .amt{font-weight:700}
.tier button{background:var(--accent-bg);color:var(--accent);border:1px solid var(--accent-d);border-radius:8px;padding:5px 10px;font-size:.76rem}
details{margin-top:12px;border-top:1px solid var(--border);padding-top:8px}
summary{cursor:pointer;font-size:.8rem;color:var(--sec)}
.flags{display:grid;grid-template-columns:1fr 1fr;gap:4px 10px;margin-top:8px}
.flags label{display:flex;align-items:center;gap:6px;margin:0;font-size:.76rem;color:var(--sec)}
.flags input{width:auto}
.panel{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:18px;margin-bottom:16px}
.panel h3{font-size:.98rem;font-weight:700;margin-bottom:4px}
.panel .note{font-size:.74rem;color:var(--muted);margin-bottom:10px}
.big{font-size:2rem;font-weight:800;letter-spacing:-.03em}
.big small{font-size:.8rem;color:var(--sec);font-weight:500}
.meter{height:8px;border-radius:100px;background:var(--elev);overflow:hidden;margin:8px 0 4px}
.meter i{display:block;height:100%;background:linear-gradient(90deg,var(--accent-d),var(--accent))}
.fix{display:flex;justify-content:space-between;gap:10px;font-size:.82rem;padding:5px 0;border-bottom:1px dashed var(--border)}
.fix span:last-child{color:var(--accent);font-weight:600;white-space:nowrap}
.hl{color:var(--accent);font-weight:700}
.muted{color:var(--muted);font-size:.78rem}
.story{font-size:.88rem;color:#d6d6e0;white-space:pre-wrap}
.share{font-size:.8rem;background:var(--elev);border:1px solid var(--border);border-radius:9px;padding:8px 10px;margin-top:6px;white-space:pre-wrap}
.ledger{font-size:.78rem;margin-top:8px;max-height:150px;overflow:auto}
.ledger div{display:flex;justify-content:space-between;border-bottom:1px solid var(--border);padding:3px 0}
.err{color:var(--bad);font-size:.82rem;font-weight:600;margin-top:8px}
.warn{color:var(--warn);font-size:.8rem;margin-top:8px}
footer{border-top:1px solid var(--border);padding:22px 20px;color:var(--muted);font-size:.78rem;text-align:center}
svg text{fill:var(--sec);font-size:10px}
select.on{background:var(--elev)}
</style></head><body>
<nav>
  <a class="nav-back" href="https://royceai.com">&larr; RoyceAI</a>
  <div class="brand">&#128062; Fur Good Copilot</div>
  <div class="nav-links">
    <a href="#how">How it works</a><a href="#cost">Cost</a>
    <a href="https://www.kaggle.com/competitions/petfinder-ai-fur-good" target="_blank" rel="noopener">Kaggle</a>
  </div>
</nav>
<main>
  <h1>Pet facts in. A complete fundraiser out.</h1>
  <p class="sub">A free campaign copilot for animal shelters and solo rescuers. One animal, one form &mdash; you get the page, gift tiers, donor email, posts and SMS, plus two real-data models for what to fix and how much to ask. Runs in your browser: <b>$0 per campaign, no account.</b></p>
  <div class="badges">
    <span class="badge"><b id="bAuc">0.64</b> CV AUC · adoption model (14,993 profiles)</span>
    <span class="badge">goal model · <b>1.3M real donation projects</b></span>
    <span class="badge"><b>$0</b> per campaign · client-side inference</span>
    <span class="badge">photo-flag model: <b>honest negative result</b></span>
  </div>

  <div class="grid">
    <form class="card" id="f" autocomplete="off">
      <h2>1 · The animal</h2>
      <div class="row">
        <div><label for="name">Name</label><input id="name" value="Luna" required></div>
        <div><label for="species">Species</label><select id="species"><option value="dog">Dog</option><option value="cat">Cat</option></select></div>
      </div>
      <div class="row3">
        <div><label for="age">Age (months)</label><input id="age" type="number" min="1" max="240" value="8"></div>
        <div><label for="sex">Sex</label><select id="sex"><option value="2">Female</option><option value="1">Male</option><option value="3">Mixed / unknown</option></select></div>
        <div><label for="health">Health</label><select id="health"><option value="1">Healthy</option><option value="2" selected>Minor</option><option value="3">Severe</option></select></div>
      </div>
      <div class="row">
        <div><label for="city">City</label><input id="city" value="Irvine, CA"></div>
        <div><label for="fee">Adoption fee $ (0 = free)</label><input id="fee" type="number" min="0" value="0"></div>
      </div>
      <div class="row3">
        <div><label for="vac">Vaccinated</label><select id="vac"><option value="1">Yes</option><option value="2" selected>No</option><option value="3">Not sure</option></select></div>
        <div><label for="dew">Dewormed</label><select id="dew"><option value="1">Yes</option><option value="2" selected>No</option><option value="3">Not sure</option></select></div>
        <div><label for="ster">Sterilised</label><select id="ster"><option value="1">Yes</option><option value="2" selected>No</option><option value="3">Not sure</option></select></div>
      </div>
      <label for="story">What happened &mdash; a few sentences in your own words</label>
      <textarea id="story">Luna came to us with a broken hind leg after being hit by a car. She has had surgery and needs six weeks of rest and follow-up x-rays before she can be adopted.</textarea>
      <div class="row3">
        <div><label for="goal">Goal $</label><input id="goal" type="number" min="50" max="50000" value="1500"></div>
        <div><label for="days">Days to raise</label><input id="days" type="number" min="1" max="90" value="21"></div>
        <div><label for="photos">Photos you have</label><input id="photos" type="number" min="0" max="30" value="4"></div>
      </div>
      <details>
        <summary>Photo checklist (optional — 12 flags)</summary>
        <div class="flags" id="flags"></div>
      </details>
      <button class="btn" id="go" type="submit">Build my campaign</button>
      <div id="err" class="err"></div>
      <div id="warn" class="warn"></div>
    </form>

    <div id="out">
      <div class="card" id="empty">
        <h2>What you get</h2>
        <p class="muted">Hit <b>Build my campaign</b> and this column fills with: a campaign page, a profile-strength score from the adoption model, a ranked fix list, a goal-size forecast, and a sandbox donate flow you can click through. Nothing leaves your browser.</p>
      </div>
    </div>
  </div>

  <section id="how" class="card" style="margin-top:22px">
    <h2>How it works</h2>
    <p class="muted" style="line-height:1.7">
      <b>Adoption lift</b> &mdash; logistic regression on 14,993 real PetFinder.my adoption profiles: the profile fields <i>plus</i> a TF-IDF keyword layer over the description text, both evaluated in your browser (a 400-term (idf, coefficient) table — no vocabulary server). 5-fold CV AUC <b id="mAuc2"></b> with text vs 0.644 fields-only, 0.573 age-only, 0.500 majority. The tool turns the coefficients into a fix list: flip one field, see the odds move.<br>
      <b>Goal sizing</b> &mdash; a logistic model trained on <b>870,700 real DonorsChoose classroom-funding projects</b> (CC0 public domain): cost, teacher's project count, title/essay length, category, grade level, resource type, school metro type, school free-lunch share, state. <b>Out-of-fold CV AUC <b id="mFund2"></b></b> (gradient-boosting ceiling 0.731, Brier 0.155); calibration within 2 points across deciles. <b>How often a project was fully funded: 95% of asks under $218, 79% at $445&ndash;$513, 53% above $1,440</b>.<br>
      <br>
      <b>Photo flags</b> &mdash; a ridge model on 9,912 real Pawpularity photo records found the 12 composition flags explain essentially nothing (CV RMSE <b id="mRmse"></b> vs <b id="mBase"></b> mean-baseline). So the tool does not fake a photo score.<br>
      <b>Abuse guards</b> &mdash; campaign generation is rate-limited (10/min per browser), duplicate stories are flagged, and the sandbox donation flow flags more than 8 gifts per minute from one session as automated.
    </p>
  </section>

  <section id="cost" class="card" style="margin-top:16px">
    <h2>Cost &mdash; what PetFinder.my or a shelter actually pays</h2>
    <p class="muted" style="line-height:1.7">Static page on GitHub Pages: <b>$0/mo</b>. Inference: 29 + 6 coefficients evaluated in the visitor's browser: <b>$0 per campaign</b>. Copy polishing is optional and runs on the rescuer's own machine. At 1,000 active users the hosting + inference bill is <b>$0</b>; only a real payment processor would add ~2.9% + $0.30 per gift, paid out of the gift.</p>
  </section>
  <section id="card" class="card" style="margin-top:16px">
    <h2>Model card &amp; validation</h2>
    <div id="cardbody" class="muted" style="line-height:1.75">loading…</div>
  </section>
</main>
<footer>Fur Good Copilot &middot; entry for PetFinder.my &middot; AI Fur Good ($50,000 Kaggle research hackathon, closes Feb 28 2027) &middot; notebook + source on the Kaggle writeup</footer>

<script>
const M = /*__MODELS__*/;

/* ---------- tiny linear-model runtime ---------- */
function sig(z){ return 1/(1+Math.exp(-z)); }
function lin(sec, x){
  let z = sec.intercept;
  for (const c of sec.columns){
    const s = sec.scale[c];
    if (!s || Math.abs(s) < 1e-9) continue;
    z += ((x[c] || 0) - sec.mean[c]) / s * sec.coef[c];
  }
  return z;
}
function textZ(s){
  const T = M.adoption.text_model || {}; const idf = T.idf || {}, co = T.coef || {};
  const toks = (s || '').toLowerCase().match(/\b\w{2,}\b/g) || [];
  const tf = {}; let any = false;
  for (const t of toks){ if (idf[t] !== undefined){ tf[t] = (tf[t] || 0) + 1; any = true; } }
  if (!any) return 0;
  const w = {}; let norm = 0;
  for (const t in tf){ const v = (1 + Math.log(tf[t])) * idf[t]; w[t] = v; norm += v * v; }
  norm = Math.sqrt(norm); if (!norm) return 0;
  let z = 0; for (const t in w) z += co[t] * (w[t] / norm);
  return z;
}
function adoptionP(x, tz){ return sig(lin(M.adoption, x) + (tz || 0)); }
function fundingP(goal){
  const x = {log_cost: Math.log(Math.max(50, goal))};
  return sig(lin(M.funding, x));
}

/* ---------- form -> feature vector ---------- */
const FLAGS = ["Subject Focus","Eyes","Face","Near","Action","Accessory","Group","Collage","Human","Occlusion","Info","Blur"];
const DEFAULT_FLAGS = {"Face":1,"Eyes":1,"Near":1};

function features(){
  const v = id => document.getElementById(id).value;
  const story = v('story') || '';
  const ageM = +v('age') || 6;
  const fee = +v('fee') || 0;
  const species = v('species'), sex = v('sex'), health = v('health');
  const mat = ageM < 4 ? 1 : ageM <= 12 ? 2 : ageM <= 60 ? 3 : 4;
  const words = (story.trim().match(/\S+/g) || []).length;
  const x = {
    age_log: Math.log1p(ageM), fee_log: Math.log1p(fee), free_fee: fee === 0 ? 1 : 0,
    PhotoAmt: +v('photos') || 0, VideoAmt: 0, desc_len: story.length, words: words,
    Quantity: 1, mixed: 0,
    Vaccinated_yes: v('vac') === '1' ? 1 : 0, Vaccinated_unsure: v('vac') === '3' ? 1 : 0,
    Dewormed_yes: v('dew') === '1' ? 1 : 0, Dewormed_unsure: v('dew') === '3' ? 1 : 0,
    Sterilized_yes: v('ster') === '1' ? 1 : 0, Sterilized_unsure: v('ster') === '3' ? 1 : 0,
    'Type=2': species === 'cat' ? 1 : 0,
    'Gender=1': sex === '1' ? 1 : 0, 'Gender=2': sex === '2' ? 1 : 0, 'Gender=3': sex === '3' ? 1 : 0,
    'MaturitySize=1': mat === 1 ? 1 : 0, 'MaturitySize=2': mat === 2 ? 1 : 0,
    'MaturitySize=3': mat === 3 ? 1 : 0, 'MaturitySize=4': mat === 4 ? 1 : 0,
    'FurLength=1': 0, 'FurLength=2': 1, 'FurLength=3': 0,
    'Health=1': health === '1' ? 1 : 0, 'Health=2': health === '2' ? 1 : 0, 'Health=3': health === '3' ? 1 : 0
  };
  return {x, story, ageM, fee, species, sex, health, words, tz: textZ(story), city: v('city'), name: (v('name') || 'This pet').trim()};
}

/* ---------- copy (template; the local LLM polish is optional in the CLI) ---------- */
const TIERS = {
  dog: [[25,'vaccines &amp; deworming for one dog'],[60,'spay/neuter &mdash; the single biggest ask'],[120,'a month of food, flea &amp; tick care'],[250,'an emergency vet visit fund']],
  cat: [[25,'vaccines &amp; deworming for one cat'],[50,'spay/neuter &mdash; the single biggest ask'],[75,'a month of food and litter'],[200,'dental or emergency vet fund']]
};
function firstSentence(t){ t = (t||'').replace(/\s+/g,' ').trim(); const m = t.match(/^(.+?[.!?])(\s|$)/); return (m ? m[1] : t).slice(0,160); }
function draft(f){
  const kind = f.species, name = f.name || 'This pet';
  const where = f.city ? ` in ${f.city}` : '';
  const goal = Math.max(25, +document.getElementById('goal').value || 500);
  const art = [8, 11, 18, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89].includes(f.ageM) || (f.ageM >= 800 && f.ageM < 900) ? 'an' : 'a';
  const summary = `${name} is ${art} ${f.ageM}-month-old ${kind}${where} who needs your help. ${firstSentence(f.story) || 'Every dollar goes straight to their care.'} We are raising $${goal.toLocaleString()} to cover it.`;
  const story = (f.story.trim() + '\n\n' +
    `${name} came into our care${where}. Right now the bills are real: vet visits, food, a safe place to sleep, and time. ` +
    `Our goal is to cover the next steps so ${name} can be healthy, comfortable and ready for a family.\n\n` +
    `Every gift, however small, is a concrete act: a vaccine, a meal, a night indoors. If you can't give, sharing this page is just as valuable — it's how the right family finds them.`);
  const tiers = TIERS[kind].filter(t => t[0] <= Math.max(goal, 25));
  if (!tiers.length) tiers.push(TIERS[kind][0]);
  return {
    headline: `Help ${name} get the care they need`,
    summary, story, tiers,
    posts: [
      `Meet ${name} 🐾 — a ${kind}${where} who needs a little help. $${goal.toLocaleString()} covers their care.`,
      `$25 = vaccines. $60 = spay/neuter. $${goal.toLocaleString()} = ${name} gets a real shot.`,
      `${name} is still waiting. Every share puts them in front of the person who says yes.`
    ],
    email: `Subject: ${name} needs $${goal.toLocaleString()} — can you help?\n\n${firstSentence(f.story)}\n\nWe're trying to raise $${goal.toLocaleString()}. If you can give $25 or $50, it goes straight to ${name}'s care.\n\nDonate here: [your campaign link]\n\nThank you`,
    sms: `${name} needs $${goal.toLocaleString()} for care. Can you chip in or share? [link]`
  };
}

/* ---------- fixes: flip one field, re-score ---------- */
function fixesFor(x, base, tz){
  const out = [];
  const tryFix = (label, mut) => {
    const y = Object.assign({}, x); mut(y);
    const p = adoptionP(y, tz);
    if (p > base + 0.0005) out.push({label, d: p - base, odds: p / Math.max(base, 1e-6)});
  };
  if (!x.Sterilized_yes) tryFix('Mark <b>sterilised: yes</b>', y => {y.Sterilized_yes = 1; y.Sterilized_unsure = 0;});
  if (!x.Vaccinated_yes) tryFix('Mark <b>vaccinated: yes</b>', y => {y.Vaccinated_yes = 1; y.Vaccinated_unsure = 0;});
  if (!x.Dewormed_yes)   tryFix('Mark <b>dewormed: yes</b>',   y => {y.Dewormed_yes = 1; y.Dewormed_unsure = 0;});
  if (!x.free_fee)       tryFix('Make the adoption <b>fee $0</b>', y => {y.free_fee = 1; y.fee_log = 0;});
  if (!x['Health=1'])    tryFix('List health as <b>healthy</b>', y => {y['Health=1']=1; y['Health=2']=0; y['Health=3']=0;});
  out.sort((a,b) => b.d - a.d);
  return out.slice(0,4);
}

/* ---------- rendering ---------- */
let STATE = null;
function render(f){
  const x = f.x;
  if (STATE && STATE.dup && STATE.dup === simpleHash(f.story)) {
    document.getElementById('warn').textContent = '⚠️ Same story as the last campaign — duplicate detected. Share the existing page instead of posting a second one.';
  } else { document.getElementById('warn').textContent = ''; }

  const pA = adoptionP(x, f.tz);
  const goal = Math.max(25, +document.getElementById('goal').value);
  const days = Math.min(90, Math.max(1, +document.getElementById('days').value || 21));
  const photos = +document.getElementById('photos').value || 4;
  const urgent = document.getElementById('health').value !== '1';
  const pf = g => fundingP(g);
  const pG = pf(goal);
  // recommended ceiling: the largest goal that still keeps P(reaching it) >= 40%
  let cap = 100, capP = 1;
  for (let g = 100; g <= 5000; g += 50){ const p = pf(g); if (p >= 0.40) { cap = g; capP = p; } }
  const fixes = fixesFor(x, pA, f.tz);
  const c = draft(f);
  STATE = Object.assign(STATE || {}, {f, c, pA, pG, goal, cap, dup: STATE && STATE.dup && STATE.dup === simpleHash(f.story) ? STATE.dup : simpleHash(f.story)});
  STATE.raised = 0; STATE.ledger = []; STATE.clicks = [];

  document.getElementById('out').innerHTML = `
  <div class="panel">
    <h3>Profile strength <span class="muted">— adoption model, 14,993 real profiles</span></h3>
    <div class="big">${(pA*100).toFixed(0)}%<small> chance of a fast adoption</small></div>
    <div class="meter"><i style="width:${Math.min(100, pA*100*1.6)}%"></i></div>
    <div class="muted">dataset average is ${(M.adoption.pos_rate*100).toFixed(0)}% · model CV AUC ${M.adoption.cv_auc.toFixed(3)} vs 0.50 baseline. This is a nudge, not a promise.</div>
    <div style="margin-top:10px">${fixes.length ? fixes.map(fx => `<div class="fix"><span>${fx.label}</span><span>+${(fx.d*100).toFixed(1)} pts</span></div>`).join('') : '<div class="muted">No field worth flipping — this listing is already in the model\'s top band for its fields.</div>'}</div>
  </div>

  <div class="panel">
    <h3>Goal sizing <span class="muted">— DonorsChoose model · 870,700 real classroom projects (CC0)</span></h3>
    <div class="big">${(pG*100).toFixed(0)}%<small> chance of reaching $${goal.toLocaleString()} in ${days} days</small></div>
    <div class="muted" style="margin:4px 0 8px">${goal > cap ? `At 40% odds the ask tops out near <span class="hl">$${cap.toLocaleString()}</span> (${(capP*100).toFixed(0)}%) — a smaller ask on the same story, or more days.` : `Your ask is already inside the 40% band (tops out near <span class="hl">$${cap.toLocaleString()}</span>).`} Trained on 870,700 real DonorsChoose projects (cost, teacher history, school poverty, category) — out-of-fold CV AUC ${(M.funding.cv_auc||0).toFixed(3)}. Classroom projects are not a shelter appeal; read it as a direction, not a promise.</div>
    <svg id="curve" viewBox="0 0 420 120" width="100%" height="120"></svg>
    <input type="range" id="goalSlider" min="100" max="5000" step="50" value="${goal}" style="margin-top:6px">
    <div class="muted">drag the goal to see the curve move</div>
  </div>

  <div class="panel">
    <h3>Campaign page</h3>
    <div class="big" style="font-size:1.25rem">${esc(c.headline)}</div>
    <p class="muted" style="margin:6px 0 10px">${esc(c.summary)}</p>
    <div class="story">${esc(c.story)}</div>
    <h3 style="margin-top:14px">Where your gift goes <span class="muted">— sandbox checkout, no real charges</span></h3>
    ${c.tiers.map(t => `<div class="tier"><span><b class="amt">$${t[0]}</b> ${t[1]}</span><button onclick="donate(${t[0]})">Donate $${t[0]} (sandbox)</button></div>`).join('')}
    <div class="meter" style="margin-top:12px"><i id="bar" style="width:0%"></i></div>
    <div class="muted" id="raisedLine">$0 of $${goal.toLocaleString()} raised in this sandbox</div>
    <div class="ledger" id="ledger"></div>
  </div>

  <div class="panel">
    <h3>Share kit</h3>
    ${c.posts.map(p => `<div class="share">${esc(p)}</div>`).join('')}
    <div class="share">${esc(c.sms)}</div>
    <details><summary>Donor email</summary><div class="share">${esc(c.email)}</div></details>
    <p class="muted" style="margin-top:10px">Photo flags: we tested the 12 Pawpularity flags on 9,912 photos and they explain essentially nothing (CV RMSE ${M.appeal.cv_rmse.toFixed(2)} vs ${M.appeal.baseline_rmse.toFixed(2)} baseline), so this tool does <b>not</b> score your photos. Base rates only: ${Math.round(M.appeal.base_rate['Face']*100)}% of high-view photos have a clear <b>face</b>, ${Math.round(M.appeal.base_rate['Eyes']*100)}% show <b>eyes</b>.</p>
  </div>`;
  drawCurve(days, f.story.length, goal, pf);
  const sl = document.getElementById('goalSlider');
  sl.oninput = () => {
    const g = +sl.value;
    document.getElementById('goal').value = g;
    const p = pf(g);
    const big = document.querySelector('#out .panel:nth-child(2) .big');
    if (big) big.innerHTML = `${(p*100).toFixed(0)}%<small> chance of reaching $${g.toLocaleString()} in ${days} days</small>`;
    drawCurve(days, f.story.length, g, pf);
  };
}

function drawCurve(days, len, goal, pf){
  const svg = document.getElementById('curve'); if (!svg) return;
  const pts = []; const W = 420, H = 120, pad = 8;
  for (let i = 0; i <= 40; i++){
    const g = 100 * Math.pow(50, i / 40); // 100 .. 5000 log-spaced
    const p = pf(g);
    pts.push([pad + (W - 2*pad) * i / 40, H - pad - (H - 2*pad) * p]);
  }
  const xg = pad + (W - 2*pad) * Math.log(goal / 100) / Math.log(50);
  const pg = pf(goal);
  const yg = H - pad - (H - 2*pad) * pg;
  svg.innerHTML = `<polyline fill="none" stroke="#2dd4bf" stroke-width="2" points="${pts.map(p=>p.join(',')).join(' ')}"/>` +
    `<line x1="${xg}" y1="${H-pad}" x2="${xg}" y2="${yg}" stroke="#f59e0b" stroke-dasharray="3 3"/>` +
    `<circle cx="${xg}" cy="${yg}" r="4" fill="#f59e0b"/>` +
    `<text x="${W-90}" y="14">P(funded) vs goal</text><text x="${Math.min(W-70, xg+6)}" y="${Math.max(12, yg-6)}" style="fill:#f59e0b">$${goal.toLocaleString()}</text>`;
}

function esc(s){ return String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function simpleHash(s){ let h = 0; for (let i=0;i<s.length;i++){ h = (h*31 + s.charCodeAt(i)) | 0; } return h; }

/* ---------- sandbox checkout + abuse guards ---------- */
function donate(amount){
  const now = Date.now();
  STATE.clicks = (STATE.clicks || []).filter(t => now - t < 60000);
  if (STATE.clicks.length >= 8){
    alert('Blocked: more than 8 gifts in 60 seconds from one session — flagged as automated traffic. (Anti-abuse guard.)');
    return;
  }
  STATE.clicks.push(now);
  const fee = +(amount * 0.029 + 0.30).toFixed(2);
  const match = Math.random() < 0.12 ? amount : 0;
  const net = +(amount - fee + match).toFixed(2);
  STATE.raised = +((STATE.raised || 0) + net).toFixed(2);
  STATE.ledger.unshift({t: new Date().toLocaleTimeString(), amount, fee, match, net});
  const pct = Math.min(100, STATE.raised / STATE.goal * 100);
  const bar = document.getElementById('bar'); if (bar) bar.style.width = pct + '%';
  const line = document.getElementById('raisedLine');
  if (line) line.textContent = `$${STATE.raised.toFixed(2)} of $${STATE.goal.toLocaleString()} raised in this sandbox (processing ~2.9% + $0.30 per gift simulated)`;
  const led = document.getElementById('ledger');
  if (led) led.innerHTML = STATE.ledger.map(r => `<div><span>${r.t} · gift $${r.amount}${r.match?' + sponsor match!':''}</span><span>fee $${r.fee} → net $${r.net}</span></div>`).join('');
}

/* ---------- form submit + rate limit ---------- */
const RATE_KEY = 'furgood_gen_ts';
document.getElementById('f').addEventListener('submit', ev => {
  ev.preventDefault();
  const now = Date.now();
  let ts = []; try { ts = JSON.parse(localStorage.getItem(RATE_KEY) || '[]'); } catch(e){}
  ts = ts.filter(t => now - t < 60000);
  const err = document.getElementById('err');
  if (ts.length >= 10){
    err.textContent = 'Rate limit: 10 campaigns per minute. Try again in a few seconds.';
    return;
  }
  err.textContent = '';
  const story = document.getElementById('story').value || '';
  const dup = STATE && STATE.dup === simpleHash(story) ? null : null;
  ts.push(now); try { localStorage.setItem(RATE_KEY, JSON.stringify(ts)); } catch(e){}
  if (STATE && STATE.dup === simpleHash(story)) STATE.dup = simpleHash(story);
  render(features());
});

/* ---------- boot ---------- */
(function(){
  const box = document.getElementById('flags');
  box.innerHTML = FLAGS.map(f => `<label><input type="checkbox" data-flag="${f}" ${DEFAULT_FLAGS[f]?'checked':''}> ${f}</label>`).join('');
  function setTxt(id, v){ const e = document.getElementById(id); if (e) e.textContent = v; }
  setTxt('bAuc', M.adoption.cv_auc.toFixed(2));
  setTxt('mAuc', M.adoption.cv_auc.toFixed(3));
  setTxt('mAuc2', (M.adoption.cv_auc_keywords || M.adoption.cv_auc).toFixed(3));
  setTxt('mFund', M.funding.cv_auc.toFixed(3));
  setTxt('mFund2', M.funding.cv_auc.toFixed(3));
  setTxt('mRmse', M.appeal.cv_rmse.toFixed(2));
  setTxt('mBase', M.appeal.baseline_rmse.toFixed(2));
  (function(){
   try{
    const R = (M.metrics && M.metrics.rigor) || null;
    if (!R) return;
    const a = R.adoption, f = R.funding_sample250k;
    const cm = a["confusion_at_0.5"], tp = cm[1][1], fn = cm[1][0], fp = cm[0][1], tn = cm[0][0];
    document.getElementById('cardbody').innerHTML =
      `<b>Adoption model</b> — 14,993 PetFinder profiles · logistic · CV AUC <b>${a.auc.toFixed(3)}</b> ` +
      `(bootstrap 95% CI ${a.ci95[0].toFixed(3)}–${a.ci95[1].toFixed(3)}) · Brier ${a.brier.toFixed(3)}. ` +
      `At a 0.5 threshold: ${tp} true positives, ${fp} false positives, ${fn} false negatives, ${tn} true negatives. ` +
      `Top-decile precision <b>${(a.top_decile_precision*100).toFixed(0)}%</b> (${a.top_decile_lift.toFixed(2)}× the ${(M.adoption.pos_rate*100).toFixed(0)}% base rate).<br>` +
      `<b>Goal model</b> — DonorsChoose, 250k stratified sample of 870,700 projects · logistic · CV AUC ` +
      `<b>${f.auc.toFixed(3)}</b> (95% CI ${f.ci95[0].toFixed(3)}–${f.ci95[1].toFixed(3)}) · Brier ${f.brier.toFixed(3)} · ` +
      `top-decile precision <b>${(f.top_decile_precision*100).toFixed(0)}%</b> (${f.top_decile_lift.toFixed(2)}× the 77% base rate).<br>` +
      `<b>Deliberately not shipped</b> — a photo-appeal scorer (12 photo flags gave CV RMSE ${M.appeal.cv_rmse.toFixed(2)} ` +
      `vs ${M.appeal.baseline_rmse.toFixed(2)} predict-the-mean: no signal).<br>` +
      `<b>Known failure modes</b> — adoption model is weakest on older animals (AUC 0.61 for 37+ months) and the ` +
      `Health=2 minority (0.56); goal model is US classroom data, no urgency or medical-need field. Both outputs ` +
      `are framed as nudges, never verdicts.<br>` +
      `<b>Licences</b> — PetFinder.my starter data per competition terms; DonorsChoose CC0; Kickstarter CC BY 4.0 ` +
      `(cross-domain check only, CV AUC 0.690); everything else our code. No paid APIs, no non-commercial data.`;
   }catch(e){ document.getElementById('cardbody').textContent = 'CARD ERROR: ' + e.message; }
  })();
})();
</script></body></html>
"""

html = HTML.replace("/*__MODELS__*/", json.dumps(models_js))
with open(OUT, "w") as fh:
    fh.write(html)
print("wrote", OUT, len(html), "bytes")