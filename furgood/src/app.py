#!/usr/bin/env python3
"""app.py — the demo web app for the AI Fur Good campaign copilot.

    python3 app.py --port 8787 [--offline]

GET  /                 intake form (pet facts + a few sentences from the rescuer)
POST /generate         form -> campaign page, saved under out/campaigns/<slug>.html
POST /api/generate     JSON in, JSON out (page_html + email + posts) — for plugins
GET  /campaigns/<f>    the generated page (kept on disk = the live demo URL)

Standard library only (plus optional requests for the local model). Runs on a
shelter's laptop; no paid API, no database.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from copilot import PetFacts, build_campaign, render_page

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "out" / "campaigns"
OFFLINE = os.environ.get("FURGOOD_OFFLINE") == "1"

FORM = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Fur Good — campaign copilot</title>
<style>
 body{margin:0;background:#f6f7f9;color:#1c2230;font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
 .wrap{max-width:680px;margin:0 auto;padding:28px 18px 60px}
 h1{font-size:26px;margin:0 0 4px} .sub{color:#5d6677;margin:0 0 18px}
 form{background:#fff;border:1px solid #e3e7ee;border-radius:14px;padding:20px}
 label{display:block;font-size:13px;font-weight:700;margin:12px 0 4px}
 input,select,textarea{width:100%;padding:10px;border:1px solid #d5dae3;border-radius:9px;font:inherit;box-sizing:border-box}
 textarea{min-height:90px} .row{display:flex;gap:12px} .row>div{flex:1}
 button{margin-top:16px;background:#0f766e;color:#fff;border:0;border-radius:10px;padding:12px 20px;font-weight:700;font-size:16px;cursor:pointer}
 .hint{font-size:12px;color:#8a93a3;margin-top:14px}
</style></head><body><div class="wrap">
<h1>🐾 Campaign copilot</h1>
<p class="sub">A small shelter's fundraiser in one form — page, tiers, donor email and share posts.</p>
<form method="post" action="/generate">
 <div class="row"><div><label>Pet name</label><input name="name" required placeholder="Luna"></div>
 <div><label>Species</label><select name="species"><option value="dog">Dog</option><option value="cat">Cat</option></select></div></div>
 <div class="row"><div><label>Breed</label><input name="breed" placeholder="Terrier mix"></div>
 <div><label>Age</label><input name="age" placeholder="2 years"></div></div>
 <div class="row"><div><label>City</label><input name="city" placeholder="Irvine, CA"></div>
 <div><label>Shelter / rescuer</label><input name="shelter" placeholder="Second Chance Rescue"></div></div>
 <label>Goal (USD)</label><input name="goal" type="number" min="50" step="50" value="1500">
 <label>Photo URL (optional)</label><input name="photo" placeholder="https://…/luna.jpg">
 <label>Donate link (optional)</label><input name="donate_url" placeholder="https://…">
 <label>The rescuer's notes — what happened, what the vet said, what they need</label>
 <textarea name="story" placeholder="Found in a parking lot with a limp. Vet says a broken hind leg, needs surgery + 6 weeks of rest."></textarea>
 <button type="submit">Build campaign →</button>
 <p class="hint">Runs locally. Copy is polished by the on-device model when available, otherwise a template — no paid API.</p>
</form></div></body></html>"""


def slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "pet").lower()).strip("-")[:40] or "pet"
    return f"{s}-{secrets.token_hex(3)}"


def pet_from(d: dict) -> PetFacts:
    def g(k, default=""):
        v = d.get(k, default)
        if isinstance(v, list):
            v = v[0] if v else default
        return v
    try:
        goal = int(float(g("goal", 1500) or 1500))
    except Exception:
        goal = 1500
    return PetFacts(name=g("name", "Pet").strip(), species=g("species", "dog"),
                    breed=g("breed"), age=g("age"), sex=g("sex"), city=g("city"),
                    shelter=g("shelter"), story=g("story"), goal_usd=goal,
                    photo=g("photo"), donate_url=g("donate_url"))


class Handler(BaseHTTPRequestHandler):
    server_version = "FurGood/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p in ("/", "/index.html"):
            return self._send(200, FORM)
        if p.startswith("/campaigns/"):
            f = OUT / os.path.basename(p)
            if f.exists():
                return self._send(200, f.read_text())
            return self._send(404, "not found")
        if p == "/health":
            return self._send(200, json.dumps({"ok": True, "offline": OFFLINE}),
                              "application/json")
        return self._send(404, "not found")

    def do_POST(self):
        p = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode(errors="ignore")
        if p == "/generate":
            d = parse_qs(raw)
            pet = pet_from({k: v[0] for k, v in d.items()})
            camp = build_campaign(pet, use_model=not OFFLINE)
            OUT.mkdir(parents=True, exist_ok=True)
            name = slug(pet.name) + ".html"
            (OUT / name).write_text(render_page(pet, camp))
            self.send_response(303)
            self.send_header("Location", f"/campaigns/{name}")
            self.end_headers()
            return
        if p == "/api/generate":
            try:
                d = json.loads(raw or "{}")
            except Exception:
                return self._send(400, json.dumps({"error": "bad json"}), "application/json")
            pet = pet_from(d)
            camp = build_campaign(pet, use_model=not OFFLINE and bool(d.get("use_model", True)))
            page = render_page(pet, camp)
            OUT.mkdir(parents=True, exist_ok=True)
            name = slug(pet.name) + ".html"
            (OUT / name).write_text(page)
            out = {"page_url": f"/campaigns/{name}", "polished": camp.get("polished"),
                   "headline": camp["headline"], "summary": camp["summary"],
                   "email_subject": camp["email_subject"], "email": camp["email"],
                   "posts": camp["posts"], "sms": camp["sms"]}
            return self._send(200, json.dumps(out), "application/json")
        return self._send(404, "not found")


def main():
    global OFFLINE
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--offline", action="store_true", help="template copy only (no model)")
    a = ap.parse_args()
    OFFLINE = OFFLINE or a.offline
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"furgood copilot on http://127.0.0.1:{a.port}  offline={OFFLINE}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
