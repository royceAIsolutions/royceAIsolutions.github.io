#!/usr/bin/env python3
"""copilot.py — AI campaign copilot for small animal shelters (PetFinder.my · AI Fur Good).

Given a pet's facts and a few sentences from the rescuer, builds a complete fundraising
campaign: headline, summary, story, "where your money goes" tiers, a public campaign
page (HTML), donor email, social posts and an SMS. Copy is polished by the local
Ollama model (qwen3.5:9b, no paid API) and falls back to deterministic templates if
the model is unavailable — the tool must work on a shelter's laptop, offline.

Entry point used by app.py and the CLI:

    from copilot import PetFacts, build_campaign, render_page
    camp = build_campaign(PetFacts(...), use_model=False)
"""
from __future__ import annotations

import html
import json
import re
import time
from dataclasses import dataclass, field
from typing import Optional

OLLAMA = "http://127.0.0.1:11434"
MODEL = "qwen3.5:9b"

TIERS = {
    "dog": [
        (25, "vaccines & deworming for one dog"),
        (60, "spay/neuter — the single biggest ask"),
        (120, "a month of food, flea & tick care"),
        (250, "an emergency vet visit fund"),
    ],
    "cat": [
        (25, "vaccines & deworming for one cat"),
        (50, "spay/neuter — the single biggest ask"),
        (75, "a month of food and litter"),
        (200, "dental or emergency vet fund"),
    ],
}


@dataclass
class PetFacts:
    name: str
    species: str = "dog"                      # dog | cat
    breed: str = ""
    age: str = ""
    sex: str = ""
    city: str = ""
    shelter: str = ""
    story: str = ""                            # rescuer's own notes, free text
    goal_usd: int = 1500
    photo: str = ""                            # URL or relative path
    donate_url: str = ""                       # where the Donate button points
    extras: dict = field(default_factory=dict)

    def clean(self) -> "PetFacts":
        sp = (self.species or "dog").strip().lower()
        self.species = "cat" if sp.startswith("c") else "dog"
        return self


# ---------------------------------------------------------------- templates
def _first_sentence(text: str, limit: int = 160) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return ""
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    s = m.group(1) if m else t
    return s[:limit]


def template_draft(pet: PetFacts) -> dict:
    pet = pet.clean()
    name = pet.name.strip() or "This pet"
    kind = "dog" if pet.species == "dog" else "cat"
    where = f" in {pet.city}" if pet.city else ""
    who = pet.shelter.strip() or "our shelter"
    age = pet.age.strip()
    breed = pet.breed.strip()

    desc = " ".join(x for x in [breed, age] if x)
    headline = f"Help {name} {('find a home' if not pet.goal_usd else 'get the care they need')}"
    summary = (
        f"{name} is a {desc + ' ' if desc else ''}{kind}{where} who needs your help. "
        f"{_first_sentence(pet.story) or 'Every dollar goes straight to their care.'} "
        f"{who} is raising ${pet.goal_usd:,} to cover it."
    ).strip()
    story = (
        (pet.story.strip() + "\n\n" if pet.story.strip() else "")
        + f"{name} came into the care of {who}{where}. "
        + (f"{'They are' if kind == 'cat' else 'He or she is'} {desc}. " if desc else "")
        + "Right now the bills are real: vet visits, food, a safe place to sleep, and — most of all — "
        "time. Our goal is to cover the next steps so that "
        f"{name} can be healthy, comfortable and ready for a family.\n\n"
        "Every gift, however small, is a concrete act: a vaccine, a meal, a night indoors. "
        "If you can't give, sharing this page is just as valuable — it's how the right family finds them."
    )
    tiers = [{"amount": a, "label": lbl} for a, lbl in TIERS[pet.species] if a <= max(pet.goal_usd, 25)]
    if not tiers:
        tiers = [{"amount": a, "label": lbl} for a, lbl in TIERS[pet.species][:1]]

    email_subject = f"{name} needs ${pet.goal_usd:,} — can you help?"
    email = (
        f"Hi,\n\n"
        f"{name} is a {kind} at {who}{where} who needs our help.\n\n"
        f"{_first_sentence(pet.story) or 'Their vet bills are piling up and we need a hand.'}\n\n"
        f"We're trying to raise ${pet.goal_usd:,}. If you can give $25 or $50, it goes straight to "
        f"{name}'s care — and if you can't, sharing this with one friend helps just as much.\n\n"
        f"Donate here: {pet.donate_url or '[campaign link]'}\n\n"
        f"Thank you,\n{who}"
    )
    posts = [
        f"Meet {name} 🐾 — a {kind}{where} who needs a little help. ${pet.goal_usd:,} covers their care. "
        f"Link in bio. {pet.donate_url or ''}".strip(),
        f"${25} = vaccines. ${60} = spay/neuter. ${pet.goal_usd:,} = {name} gets a real shot. "
        f"Donate or share: {pet.donate_url or '[link]'}",
        f"{name} is still waiting. Every share puts them in front of the person who says yes. "
        f"{pet.donate_url or ''}".strip(),
    ]
    sms = f"{name} needs ${pet.goal_usd:,} for care at {who}. Can you chip in or share? {pet.donate_url or '[link]'}"
    return {
        "headline": headline[:70],
        "summary": summary,
        "story": story,
        "tiers": tiers,
        "email_subject": email_subject,
        "email": email,
        "posts": posts,
        "sms": sms,
        "polished": False,
    }


# ---------------------------------------------------------------- model polish
def _ollama_chat(prompt: str, model: str = MODEL, timeout: int = 240) -> Optional[dict]:
    """One JSON-mode call to local Ollama with thinking disabled. None on any failure."""
    try:
        import requests
    except Exception:
        return None
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "keep_alive": "30m",
        "format": "json",
        "options": {"temperature": 0.6, "num_predict": 500},
        "messages": [
            {"role": "system", "content":
             "You write warm, concrete animal-shelter fundraising copy. No emojis in the story. "
             "Never invent medical facts that are not in the notes. Reply with JSON only."},
            {"role": "user", "content": prompt},
        ],
    }
    try:
        r = requests.post(OLLAMA + "/api/chat", json=payload, timeout=timeout)
        if r.status_code != 200:
            return None
        content = (r.json().get("message") or {}).get("content") or ""
        m = re.search(r"\{.*\}", content, flags=re.S)
        if not m:
            return None
        return json.loads(m.group(0))
    except Exception:
        return None


def model_polish(pet: PetFacts, draft: dict, model: str = MODEL) -> dict:
    prompt = (
        "Rewrite the copy for this shelter fundraiser as JSON with exactly these keys:\n"
        '{"headline": str (<=70 chars), "summary": str (<=45 words), '
        '"story": str (<=120 words, 2 short paragraphs), "email_subject": str}\n\n'
        f"Pet: {pet.name} — {pet.species}, {pet.breed or 'mixed'}, age {pet.age or 'unknown'}, "
        f"sex {pet.sex or 'unknown'}.\n"
        f"Shelter: {pet.shelter or 'local shelter'} — {pet.city or 'local'}.\n"
        f"Goal: ${pet.goal_usd}.\n"
        f"Rescuer notes (use only these facts): {pet.story or '(none provided)'}\n"
        f"Current draft to improve:\n{json.dumps({k: draft[k] for k in ('headline', 'summary', 'story', 'email_subject')})}\n"
    )
    out = _ollama_chat(prompt, model=model)
    if not out or not isinstance(out, dict):
        return draft
    for k in ("headline", "summary", "story", "email_subject"):
        v = out.get(k)
        if isinstance(v, str) and v.strip():
            draft[k] = v.strip()
    draft["polished"] = True
    # keep derived fields coherent with the polished story
    pet2 = PetFacts(**{**pet.__dict__})
    t = template_draft(pet2)
    draft["email"] = draft["email"].replace(draft["email_subject"], draft["email_subject"])
    if draft.get("email_subject"):
        first = draft["email"].split("\n", 1)
        if len(first) == 2:
            draft["email"] = draft["email"]
    draft.setdefault("posts", t["posts"])
    return draft


def build_campaign(pet: PetFacts, use_model: bool = True,
                   model: str = MODEL, timeout: int = 240) -> dict:
    draft = template_draft(pet)
    if use_model and pet.story.strip():
        draft = model_polish(pet, draft, model=model)
    return draft


# ---------------------------------------------------------------- page
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>[[headline]] — [[name]]</title>
<meta name="description" content="[[summary_attr]]">
<style>
 :root{--ink:#1c2230;--muted:#5d6677;--accent:#0f766e;--bg:#f6f7f9;--card:#fff;--line:#e3e7ee}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);
   font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
 .wrap{max-width:780px;margin:0 auto;padding:24px 18px 64px}
 .card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px;margin:16px 0}
 .photo{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:14px;background:#e8edf3;display:block}
 .kicker{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);font-weight:700}
 h1{font-size:30px;line-height:1.15;margin:8px 0 6px}
 p.lead{color:var(--muted);margin:6px 0 0}
 .bar{height:14px;border-radius:99px;background:#e6ebf2;overflow:hidden;margin:16px 0 8px}
 .bar>i{display:block;height:100%;background:var(--accent);width:[[pct]]%}
 .row{display:flex;justify-content:space-between;font-size:14px;color:var(--muted)}
 .tiers{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-top:6px}
 .tier{border:1px solid var(--line);border-radius:12px;padding:12px}
 .tier b{display:block;font-size:20px;color:var(--accent)}
 .donate{display:inline-block;margin-top:14px;background:var(--accent);color:#fff;text-decoration:none;
   padding:13px 22px;border-radius:11px;font-weight:700}
 .meta{font-size:14px;color:var(--muted)}
 h2{font-size:19px;margin:0 0 8px}
 .story p{margin:0 0 12px}
 footer{font-size:12px;color:#8a93a3;text-align:center;margin-top:24px}
</style></head><body><div class="wrap">
 <div class="card">
   [[photo_html]]
   <div class="kicker">[[shelter]] · [[city]]</div>
   <h1>[[headline]]</h1>
   <p class="lead">[[summary]]</p>
   <div class="bar"><i></i></div>
   <div class="row"><span>Goal</span><span>${goal:,} · [[goal_note]]</span></div>
   <a class="donate" href="[[donate_href]]" rel="noopener">Donate now</a>
 </div>
 <div class="card story"><h2>Their story</h2>[[story_html]]</div>
 <div class="card"><h2>Where your gift goes</h2><div class="tiers">[[tiers_html]]</div></div>
 <div class="card"><h2>Share</h2><p class="meta">[[share_html]]</p></div>
 <footer>Built with the free AI Fur Good campaign copilot · runs on a shelter laptop, no paid API</footer>
</div></body></html>
"""


def _sub(tpl: str, vals: dict) -> str:
    return re.sub(r"\[\[(\w+)\]\]", lambda m: str(vals.get(m.group(1), "")), tpl)


def _paras(text: str) -> str:
    parts = [p.strip() for p in re.split(r"\n\s*\n|\r\n\r\n", text or "") if p.strip()]
    return "".join(f"<p>{html.escape(p)}</p>" for p in parts) or "<p></p>"


def render_page(pet: PetFacts, camp: dict) -> str:
    pet = pet.clean()
    photo_html = ""
    if pet.photo:
        photo_html = f'<img class="photo" src="{html.escape(pet.photo)}" alt="{html.escape(pet.name)}">'
    tiers = "".join(
        f'<div class="tier"><b>${t["amount"]}</b>{html.escape(t["label"])}</div>'
        for t in camp.get("tiers", []))
    share = " · ".join(html.escape(p) for p in camp.get("posts", []))
    return _sub(PAGE, dict(
        headline=html.escape(camp["headline"]), name=html.escape(pet.name),
        summary_attr=html.escape(camp["summary"]),
        summary=html.escape(camp["summary"]), shelter=html.escape(pet.shelter or "Shelter"),
        city=html.escape(pet.city or ""), goal=int(pet.goal_usd), goal_note="0 raised · be first",
        pct=3, donate_href=html.escape(pet.donate_url or "#"), photo_html=photo_html,
        story_html=_paras(camp["story"]), tiers_html=tiers, share_html=share))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Generate a shelter campaign from pet facts.")
    ap.add_argument("--name", required=True); ap.add_argument("--species", default="dog")
    ap.add_argument("--breed", default=""); ap.add_argument("--age", default="")
    ap.add_argument("--city", default=""); ap.add_argument("--shelter", default="")
    ap.add_argument("--story", default=""); ap.add_argument("--goal", type=int, default=1500)
    ap.add_argument("--photo", default=""); ap.add_argument("--donate-url", default="")
    ap.add_argument("--offline", action="store_true", help="template copy only, no model")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    pet = PetFacts(a.name, a.species, a.breed, a.age, city=a.city, shelter=a.shelter,
                   story=a.story, goal_usd=a.goal, photo=a.photo, donate_url=a.donate_url)
    camp = build_campaign(pet, use_model=not a.offline)
    page = render_page(pet, camp)
    print(json.dumps({k: v for k, v in camp.items() if k not in ("story", "email")}, indent=2)[:1200])
    if a.out:
        open(a.out, "w").write(page)
        print("wrote", a.out)
