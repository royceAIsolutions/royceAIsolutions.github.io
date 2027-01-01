#!/usr/bin/env python3
"""selftest.py — offline checks for the AI Fur Good copilot (no network, no model)."""
from __future__ import annotations

import json
import os
import pathlib
import sys
import threading
import urllib.request
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.environ["FURGOOD_OFFLINE"] = "1"

from copilot import PetFacts, build_campaign, render_page, template_draft  # noqa: E402
import app as web  # noqa: E402

PET = PetFacts(name="Luna", species="dog", breed="Terrier mix", age="2 years",
               city="Irvine, CA", shelter="Second Chance Rescue",
               story="Found in a parking lot with a limp. Vet says a broken hind leg, needs surgery + 6 weeks of rest.",
               goal_usd=1500, donate_url="https://example.org/donate/luna")


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(detail)) if detail else ""))
    return bool(cond)


def main():
    ok = 0
    ok += check("template headline names the pet", "Luna" in template_draft(PET)["headline"])
    camp = build_campaign(PET, use_model=False)
    ok += check("four tiers for a dog goal", len(camp["tiers"]) == 4, camp["tiers"])
    ok += check("email carries the donate link", "example.org/donate/luna" in camp["email"])
    ok += check("three social posts", len(camp["posts"]) == 3)
    page = render_page(PET, camp)
    ok += check("page is html with headline", page.startswith("<!doctype html>") and "Luna" in page)
    ok += check("page renders tiers", "spay/neuter" in page)

    bad = PetFacts(name="<script>alert(1)</script>", story="<img src=x onerror=alert(1)>")
    p2 = render_page(bad, template_draft(bad))
    ok += check("escaping: no raw script/img tags", "<script>alert(1)" not in p2 and "<img src=x" not in p2)

    # HTTP: serve on an ephemeral port, exercise the form + JSON API
    srv = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        body = urllib.request.urlopen(base + "/", timeout=10).read().decode()
        ok += check("GET / serves the form", "<form" in body and 'name="story"' in body)

        payload = json.dumps({"name": "Milo", "species": "cat", "story": "Stray kitten, needs vaccines.",
                              "goal": 800, "use_model": False}).encode()
        req = urllib.request.Request(base + "/api/generate", data=payload,
                                     headers={"Content-Type": "application/json"})
        out = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
        ok += check("API returns page + copy", out.get("page_url", "").startswith("/campaigns/")
                    and "Milo" in out.get("email", ""), out.get("page_url"))
        pg = urllib.request.urlopen(base + out["page_url"], timeout=10).read().decode()
        ok += check("generated page is served", "Milo" in pg and "spay/neuter" in pg)

        form = urllib.parse.urlencode({"name": "Rex", "species": "dog", "goal": "1000",
                                       "story": "Needs a dental."}).encode()
        req = urllib.request.Request(base + "/generate", data=form)
        r = urllib.request.urlopen(req, timeout=20)
        ok += check("form POST redirects to the page", r.status == 200 and "Rex" in r.read().decode())
    finally:
        srv.shutdown()
    total = 11
    print(f"furgood selftest {ok}/{total}")
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
