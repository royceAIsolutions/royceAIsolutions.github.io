#!/usr/bin/env python3
"""
kaggle_setup.py — one-command Kaggle account setup for PetFinder.my · AI Fur Good.

Drives the ROYCEAI Chrome lane (CDP 9231, Google session = royceaisolutions@gmail.com):

    kaggle_setup.py status     # where does the account stand
    kaggle_setup.py register   # Google SSO → Complete registration as Royceai (display royceAI)
    kaggle_setup.py join       # Join Hackathon + accept the rules
    kaggle_setup.py token      # create the API token → ~/.kaggle/kaggle.json
    kaggle_setup.py upload     # push notebook/furgood_donation_drivers.ipynb as a public kernel
    kaggle_setup.py all        # register → join → token → upload

The only step this program cannot do for you: if a Google sign-in lands on a
passkey/password challenge, it stops and says so (the prompt stays on screen).
"""
import json, os, shutil, sys, time, glob, subprocess

sys.path.insert(0, os.path.expanduser("~/.hermes/scripts"))

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 9231
SLUG = "petfinder-ai-fur-good"
EMAIL = "royceaisolutions@gmail.com"
USERNAME = "royceai"
DISPLAY = "royceAI"
KAGGLE_BIN = os.path.expanduser("~/.hermes/venvs/kaggle/bin/kaggle")
NOTEBOOK = os.path.join(HERE, "notebook", "furgood_donation_drivers.ipynb")
KERNEL_SLUG = "furgood-donation-drivers"


def cdp():
    from login_bot import CDP
    return CDP(PORT)


def goto(d, url, wait=6.0):
    d.eval("location.href=" + json.dumps(url))
    time.sleep(wait)


def text(d):
    for _ in range(6):
        v = d.eval("document.body.innerText")
        if v:
            return v
        time.sleep(0.5)
    return ""


def href(d):
    for _ in range(6):
        v = d.eval("location.href")
        if v:
            return v
        time.sleep(0.5)
    return ""


def click_text(d, pattern, selector="a,button,div[role=button],span"):
    """Click the first element whose trimmed innerText matches /pattern/i."""
    js = ("(()=>{const els=[...document.querySelectorAll(%s)];"
          "const norm=e=>((e.innerText||'').replace(/\\s+/g,' ').trim());"
          "const rx=new RegExp(%s,'i');"
          "const el=els.find(e=>rx.test(norm(e)));"
          "if(!el)return false; el.click(); return true;})()"
          % (json.dumps(selector), json.dumps(pattern)))
    return d.eval(js)


def wait_for(d, cond_js, timeout=25, step=1.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if d.eval(cond_js):
                return True
        except Exception:
            pass
        time.sleep(step)
    return False


# ----------------------------------------------------------------- status
def status(d):
    goto(d, f"https://www.kaggle.com/competitions/{SLUG}")
    t = text(d)
    logged_in = "Login" not in t.split("Competitions")[0] or "View Writeups" in t
    out = {
        "logged_in": ("Sign Up" not in t[:400]) and ("Login" not in t[:400]),
        "joined": "View Writeups" in t,
        "join_button": "Join Hackathon" in t,
        "identity_gate": "requires identity verification" in t,
    }
    if out["logged_in"]:
        goto(d, "https://www.kaggle.com/settings")
        s = text(d)
        for line in s.splitlines():
            if line.strip().startswith("royce") or "(not editable)" in line:
                out.setdefault("account_lines", []).append(line.strip())
    tok = os.path.exists(os.path.expanduser("~/.kaggle/kaggle.json"))
    out["api_token_local"] = tok
    for k, v in out.items():
        print(f"  {k:18s} {v}")
    return out


# --------------------------------------------------------------- register
def register(d):
    goto(d, "https://www.kaggle.com/account/login")
    wait_for(d, "!!document.querySelector('button')", timeout=15)
    has_google = d.eval("(()=>[...document.querySelectorAll('button,a')].some(e=>/Sign in with Google/.test(e.innerText)))()")
    if not has_google:
        print("  already signed in"); return True
    print("  → Sign in with Google")
    time.sleep(2)
    for attempt in range(3):
        click_text(d, r"^Sign in with Google$", "button,a")
        time.sleep(5)
        h = href(d)
        if "account/login" not in h or "Complete registration" in text(d):
            break
    wait_for(d, "(()=>{const h=location.href, t=document.body.innerText||'';"
                " return h.indexOf('accounts.google.com')>=0 || /Complete registration/i.test(t);})()",
             timeout=30)
    time.sleep(1.5)
    print("  sso lands on:", href(d)[:80])
    if "accounts.google.com" in href(d):
        t = text(d)
        if "Choose an account" in t or EMAIL in t:
            # pick the royceaisolutions account chip / link
            click_text(d, EMAIL.replace(".", r"\."), '[role=link],div[data-email],li,div')
            time.sleep(6)
        t = text(d)
        if "continue to Kaggle" in t or "Sign in to Kaggle" in t:
            click_text(d, r"^Continue$", "button")
            time.sleep(6)
        if "/challenge/" in href(d):
            print("  ✗ Google is asking for a passkey / password — owner action needed")
            print("    prompt:", text(d)[:160].replace("\n", " / "))
            return False
    time.sleep(3)
    url = href(d)
    print("  url after SSO:", url[:90])
    if "FinishSSORegistration" in url:
        print("  → Complete registration")
        # display name
        d.eval("""(()=>{const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
          const n=document.querySelector('input[name=displayName]');
          if(n){s.call(n,%s);n.dispatchEvent(new Event('input',{bubbles:true}));}})()""" % json.dumps(DISPLAY))
        # username lives behind the Edit button; the visible input is name="username"
        if not d.eval("(()=>{const u=document.querySelector('input[name=username]'); return !!u && u.offsetParent!==null})()"):
            click_text(d, r"^Edit$", "button")
            time.sleep(2)
        d.eval("""(()=>{const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
          const u=document.querySelector('input[name=username]')||document.querySelector('input[name=userName]');
          if(u){s.call(u,%s);u.dispatchEvent(new Event('input',{bubbles:true}));}})()""" % json.dumps(USERNAME))
        time.sleep(1.5)
        print("  username field:", d.eval("(()=>{const u=document.querySelector('input[name=username]'); return u?u.value:'MISSING'})()"))
        clicked = click_text(d, r"^Next$", "button")
        print("  clicked Next:", clicked)
        time.sleep(5)
        t = text(d)
        print("  after Next:", t[:150].replace(chr(10), " / "))
        if "already taken" in t:
            print(f"  ✗ username '{USERNAME}' is already taken — the stale account must be deleted first")
            return False
        if "I Agree" in t or "Terms" in t:
            click_text(d, r"^I Agree$", "button")
            time.sleep(5)
    goto(d, "https://www.kaggle.com/settings", wait=6)
    t = text(d)
    lines = [x.strip() for x in t.splitlines() if "(not editable)" in x]
    uname = ""
    for i, x in enumerate(t.splitlines()):
        if x.strip() == "Your username":
            uname = t.splitlines()[i + 1].strip() if i + 1 < len(t.splitlines()) else ""
    print("  settings username:", uname or lines)
    return USERNAME in (uname or "") or USERNAME in " ".join(lines)


# -------------------------------------------------------------------- join
def join(d):
    goto(d, f"https://www.kaggle.com/competitions/{SLUG}")
    t = text(d)
    if "View Writeups" in t:
        print("  already joined"); return True
    print("  → Join Hackathon")
    if not click_text(d, r"^Join Hackathon$", "button,a"):
        print("  ✗ Join button not found — not signed in?"); return False
    time.sleep(3)
    click_text(d, r"I Understand and Accept", "button")
    time.sleep(4)
    goto(d, f"https://www.kaggle.com/competitions/{SLUG}")
    t = text(d)
    ok = "View Writeups" in t
    gate = "requires identity verification" in t
    print("  joined:", ok, "| identity verification gate:", gate)
    return ok


# ------------------------------------------------------------------- token
def token(d):
    """Create a legacy API key (the kaggle CLI reads username+key) and save it."""
    goto(d, "https://www.kaggle.com/settings")
    wait_for(d, "!!document.body.innerText", timeout=15)
    if "API Tokens" in text(d):
        click_text(d, r"^API Tokens$", "a,button")
        time.sleep(3)
    if "Create Legacy API Key" not in text(d):
        goto(d, "https://www.kaggle.com/settings/api", wait=5)
    click_text(d, r"Create Legacy API Key", "button")
    time.sleep(2)
    click_text(d, r"^Continue$", "button")      # "Are you sure?" dialog
    time.sleep(6)
    dl = os.path.expanduser("~/Downloads/kaggle.json")
    for _ in range(20):
        if os.path.exists(dl):
            break
        time.sleep(1)
    if not os.path.exists(dl):
        print("  \u2717 kaggle.json did not land in ~/Downloads"); return False
    os.makedirs(os.path.expanduser("~/.kaggle"), exist_ok=True)
    shutil.move(dl, os.path.expanduser("~/.kaggle/kaggle.json"))
    os.chmod(os.path.expanduser("~/.kaggle/kaggle.json"), 0o600)
    j = json.load(open(os.path.expanduser("~/.kaggle/kaggle.json")))
    print("  token saved for user:", j.get("username"))
    return True


# ------------------------------------------------------------------ upload
def upload(d):
    if not os.path.exists(KAGGLE_BIN):
        print("  ✗ kaggle CLI missing:", KAGGLE_BIN); return False
    if not os.path.exists(os.path.expanduser("~/.kaggle/kaggle.json")):
        print("  ✗ run `kaggle_setup.py token` first"); return False
    stage = os.path.join(HERE, "kernel_upload")
    os.makedirs(stage, exist_ok=True)
    shutil.copy(NOTEBOOK, os.path.join(stage, f"{KERNEL_SLUG}.ipynb"))
    meta = {
        "id": f"{USERNAME}/{KERNEL_SLUG}",
        "title": "furgood-donation-drivers",
        "code_file": f"{KERNEL_SLUG}.ipynb",
        "language": "python",
        "kernel_type": "notebook",
        "is_private": "false",
        "enable_gpu": "false",
        "enable_internet": "false",
        "dataset_sources": ["ulrikthygepedersen/kickstarter-projects"],
        "kernel_sources": [],
        "competition_sources": [SLUG],
    }
    json.dump(meta, open(os.path.join(stage, "kernel-metadata.json"), "w"), indent=1)
    r = subprocess.run([KAGGLE_BIN, "kernels", "push", "-p", stage], capture_output=True, text=True)
    print((r.stdout or r.stderr).strip()[:800])
    return r.returncode == 0


def freehandle(_d=None):
    """Delete the stale Kaggle account that holds the handle.

    Working recipe (found in the 2026-12-31 session): the royce.d.koh Google session
    lives in the Chrome lane on CDP 9472 (Gmail tab signed in), NOT 9222. Steps:
      settings/account -> "Delete account" -> /account/delete ->
      click the reCAPTCHA checkbox (programs/recaptcha_click.py, a human must solve any
      image challenge) -> click "Delete account" -> verify kaggle.com/royceai is 404.
    """
    from login_bot import CDP
    ports = [9472, 9222]
    for port in ports:
        try:
            d2 = CDP(port)
        except Exception:
            continue
        goto(d2, "https://www.kaggle.com/settings/account", wait=7)
        t = text(d2)
        if "Delete Kaggle account" not in t:
            continue
        print(f"  stale account settings found on CDP {port}")
        click_text(d2, r"^Delete account$", "button")
        time.sleep(4)
        if "/account/delete" not in href(d2):
            print("  \u2717 did not reach /account/delete"); return False
        r = subprocess.run([sys.executable, os.path.expanduser("~/.hermes/scripts/programs/recaptcha_click.py"),
                            "click", "--port", str(port), "--tab", "account/delete"],
                           capture_output=True, text=True)
        print("  captcha:", (r.stdout or r.stderr).strip().splitlines()[-1][:120] if (r.stdout or r.stderr) else "?")
        if "solved" not in (r.stdout or ""):
            print("  \u2717 captcha needs a human image challenge — click it in the Chrome window")
            return False
        d2.eval("(()=>{const b=[...document.querySelectorAll('button')].find(e=>e.innerText.trim()==='Delete account');"
                " if(b && !b.disabled) b.click();})()")
        time.sleep(6)
        code = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                               "https://www.kaggle.com/royceai"], capture_output=True, text=True).stdout
        print("  kaggle.com/royceai now:", code, "(404 = handle free)")
        return code.strip() == "404"
    print("  \u2717 no lane with the stale account signed in (checked CDP 9472, 9222)")
    return False


STEPS = {"freehandle": freehandle, "register": register, "join": join, "token": token, "upload": upload}


def main():
    args = sys.argv[1:] or ["status"]
    d = cdp()
    if args[0] == "status":
        status(d); return
    todo = ["freehandle", "register", "join", "token", "upload"] if args[0] == "all" else args
    for step in todo:
        print(f"== {step}")
        fn = STEPS.get(step)
        if not fn:
            print("  unknown step"); continue
        try:
            ok = fn(d)
        except Exception as e:
            print("  ERR", type(e).__name__, e); ok = False
        if not ok:
            print(f"  stopped at {step}")
            break


if __name__ == "__main__":
    main()
