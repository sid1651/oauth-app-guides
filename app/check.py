"""Self-check for the deterministic logic: uv run python -m app.check"""
from app.guide import (Claim, Entry, Guide, GuideDraft, Scope, Step, apply_links, classify_probe, gate, icon_links, query_for,
                       slugify)
from app.main import T
from app.pipeline import name_and_slug

# input -> toolkit search query
assert query_for("https://www.hubspot.com/") == "hubspot"
assert query_for("linear.app") == "linear"
assert query_for("app.hubspot.com/oauth") == "hubspot"
assert query_for("Google Sheets") == "google sheets"
assert slugify("Google Sheets!") == "google-sheets"
assert name_and_slug("  Acme Widgets ", None) == ("Acme Widgets", "acme-widgets")
assert name_and_slug("https://www.strava.com/", None) == ("Strava", "strava")  # a website with no toolkit is named by its brand
assert name_and_slug("linear.app", {"name": "Linear", "toolkit": "linear"}) == ("Linear", "linear")

# a site's icon: apple-touch-icon first, then the largest declared size, then /favicon.ico (tags as real sites write them)
assert icon_links('''<link rel="icon" href="/assets/icons/favicon-16x16.png" sizes="16x16"/>
<link
  rel="apple-touch-icon" href="/assets/icons/apple-touch-icon.png" sizes="180x180"/>
<link rel='icon' href="//cdn.x.com/fav-96.png" sizes='96x96'><link rel="mask-icon" href="/mask.svg">''', "https://ouraring.com/en") == [
    "https://ouraring.com/assets/icons/apple-touch-icon.png", "https://cdn.x.com/fav-96.png",
    "https://ouraring.com/assets/icons/favicon-16x16.png", "https://ouraring.com/favicon.ico"]
assert icon_links("<html>no icons</html>", "https://x.com/a/b") == ["https://x.com/favicon.ico"]

# authorize-URL probe, using responses seen live on 2026-10-28
assert classify_probe(200, "https://accounts.google.com/signin/oauth/error?authError=x", "Error 401: invalid_client") == "rejects_fake_client"
assert classify_probe(401, "https://oauth.pipedrive.com/oauth/authorize", '{"error":"unauthorized access"}') == "rejects_fake_client"
assert classify_probe(200, "https://linear.app/oauth/authorize?client_id=x", "Linear Loading…") == "responds"
assert classify_probe(404, "https://x.com/oauth", "Not Found") == "error"  # a dead endpoint is just an error we report
assert classify_probe(403, "https://x.com/oauth", "Attention Required! | Cloudflare") == "blocked"
# Google's error text can sit after 20k+ characters of script, so the whole page is read
assert classify_probe(200, "https://accounts.google.com/signin/oauth/error", "<script>" + "x" * 30000 + "</script>Error 401: invalid_client") == "rejects_fake_client"
# an error page we can't read is "responds", never a login wall, even under /signin/
assert classify_probe(200, "https://accounts.google.com/signin/oauth/error?authError=x", "Error 400 (Bad Request)") == "responds"

# evidence gate
def draft(**kw):
    """A minimal guide draft; pass only the sections a test needs."""
    c = lambda tag, url="": Claim(text="t", tag=tag, source_url=url)
    base = dict(difficulty="easy", difficulty_why="", dev_time=c("sourced"), launch_time=c("sourced"), flags=[],
                own_app_reasons=[], app_type=c("sourced"), prerequisites=[], steps=[], scopes=[], approval=[],
                pitfalls=[], support=[], email_subject="", email_body="")
    return GuideDraft(**(base | kw))

d = draft(prerequisites=[
    Claim(text="a", tag="tested", source_url="https://x.com/signup/"),     # browsed (trailing slash ignored) -> stays tested
    Claim(text="b", tag="tested", source_url="https://docs.x.com/a#frag"),  # seen, not browsed -> sourced
    Claim(text="c", tag="sourced", source_url="https://made-up.com/page"),  # never seen -> uncertain, url cleared
    Claim(text="d", tag="sourced", source_url="javascript:alert(1)"),       # bad scheme -> uncertain, url cleared
    Claim(text="e", tag="uncertain"),
], steps=[Step(text="s", tag="sourced", source_url="https://docs.x.com/a", actor="you",
               fields=[Entry(label="Redirect URL", value="https://wrong")]),
          Step(text="open settings", tag="tested", source_url="https://x.com/signup", actor="you",  # steps happen behind login
               url="https://x.com/settings/api")])
n = gate(d, seen={"https://docs.x.com/a": "", "https://x.com/signup": ""}, browsed={"https://x.com/signup"},
         redirect_uri="https://backend.composio.dev/api/v1/auth-apps/add")
tags = [p.tag for p in d.prerequisites]
assert tags == ["tested", "sourced", "uncertain", "uncertain", "uncertain"], tags
assert d.prerequisites[2].source_url == "" and d.prerequisites[3].source_url == ""
assert d.dev_time.tag == "uncertain"          # sourced with no url at all
assert d.steps[0].tag == "sourced"
assert d.steps[0].fields[0].value == "https://backend.composio.dev/api/v1/auth-apps/add"
assert d.steps[1].tag == "sourced"
assert n == 7, n                              # b, c, d, dev_time, launch_time, app_type, step 1

# broken source after link check -> uncertain; blocked (403) stays
d = draft(pitfalls=[Claim(text="p", tag="sourced", source_url="https://docs.x.com/gone"),
                    Claim(text="q", tag="sourced", source_url="https://docs.x.com/blocked")])
assert apply_links(d, {"https://docs.x.com/gone": 404, "https://docs.x.com/blocked": 403}) == 1
assert [p.tag for p in d.pitfalls] == ["uncertain", "sourced"]

# browser observations on the Guide go through the same gate
g = Guide(**draft().model_dump(), slug="x", app_name="X", observed=[
    Claim(text="login wall", tag="tested", source_url="https://x.com/signup"),
    Claim(text="read in docs", tag="tested", source_url="https://docs.x.com/a")])
gate(g, seen={"https://docs.x.com/a": ""}, browsed={"https://x.com/signup"}, redirect_uri="")
assert [o.tag for o in g.observed] == ["tested", "sourced"]

# a sourced number must appear on the page the agent read
d = draft(approval=[Claim(text="Capped at 100 users", tag="sourced", source_url="https://docs.x.com/caps"),
                    Claim(text="Up to 5,000 requests", tag="sourced", source_url="https://docs.x.com/limits")])
gate(d, seen={"https://docs.x.com/caps": "unverified apps have a user cap", "https://docs.x.com/limits": "OAuth app | 5,000 | hour"},
     browsed=set(), redirect_uri="")
assert [a.tag for a in d.approval] == ["uncertain", "sourced"]

# a sourced scope claim needs its scope string on the cited page
d = draft(scopes=[Scope(label="crm.objects.contacts.read", text="Read contacts", tag="sourced", review="none", source_url="https://h.com/overview"),
                  Scope(label="Gmail full access", text="https://mail.google.com/ is restricted", tag="sourced", review="restricted", source_url="https://g.com/restricted")])
gate(d, seen={"https://h.com/overview": "Scopes provide access to endpoints", "https://g.com/restricted": "restricted scopes include https://mail.google.com/"},
     browsed=set(), redirect_uri="")
assert [s.tag for s in d.scopes] == ["uncertain", "sourced"]

# "own app = own rate limits" survives only if the cited page counts limits per app/client/project
d = draft(own_app_reasons=[
    Claim(text="Your own client allocation rather than sharing rate limits", tag="sourced", source_url="https://l.app/limits"),
    Claim(text="Quota is counted per project, so you get your own", tag="sourced", source_url="https://g.com/quota"),
    Claim(text="Your own name on the consent screen", tag="sourced", source_url="https://g.com/quota")])
gate(d, seen={"https://l.app/limits": "OAuth App | 5,000 | User", "https://g.com/quota": "Per minute per project: units"},
     browsed=set(), redirect_uri="")
assert [c.text[:5] for c in d.own_app_reasons] == ["Quota", "Your "], d.own_app_reasons

# markdown version of a guide renders all ten sections
g = Guide(**draft().model_dump(), slug="x", app_name="X", composio={
    "toolkit": "x", "auth_modes": ["OAUTH2"], "managed": False, "redirect_uri": "https://backend.composio.dev/api/v1/auth-apps/add"})
md = T.get_template("guide.md").render(g=g)
heads = [l for l in md.splitlines() if l.startswith("## ")]
assert heads == ["## Summary", "## Path to production", "## Do you need your own app?", "## Before you start", "## Create the app",
                 "## Permissions", "## Getting approved", "## Pitfalls", "## When you're stuck", "## Configuration", "## Troubleshooting",
                 "## Connect it to Composio", "## Sources and gaps"], heads
assert "Yes: Composio doesn't provide an OAuth app for X" in md

# semantic check: an unsupported verdict downgrades; "supported" needs a verbatim quote; out-of-range indexes are ignored
from app.guide import apply_verdicts  # noqa: E402
group = [Claim(text="Apps need review above 10 users", tag="sourced", source_url="https://d.x/a"),
         Claim(text="Review takes 2 weeks", tag="sourced", source_url="https://d.x/a"),
         Claim(text="Free to submit", tag="sourced", source_url="https://d.x/a")]
page_text = "Apps used by more than 10 users\n  must pass review. Review usually takes about 2 weeks."
n = apply_verdicts(group, [{"i": 0, "support": "supported", "quote": "Apps used by more than 10 users must pass review."},
                           {"i": 1, "support": "supported", "quote": "a paraphrase not on the page"},
                           {"i": 2, "support": "unsupported", "quote": "x"}, {"i": 9, "support": "unsupported"}], page_text)
assert n == 1
assert [(c.support, c.tag) for c in group] == [("supported", "sourced"), ("partial", "sourced"), ("unsupported", "uncertain")], group
assert group[0].quote and not group[1].quote and not group[2].quote

# readiness: stages, blockers and snippets derived from a saved guide
import json  # noqa: E402
from datetime import date  # noqa: E402
from pathlib import Path  # noqa: E402
from app import readiness as R  # noqa: E402
lib = {p.stem.removeprefix("final-"): Guide.model_validate_json(p.read_text()) for p in Path("verification").glob("final-*.json")}
gm, li = lib["gmail"], lib["linear"]
assert "security" in {b["kind"] for b in R.blockers(gm)}, R.blockers(gm)
assert R.stages(gm)[2]["status"] == "required" and R.stages(gm)[3]["blocked_by"]
assert R.stages(li)[2]["status"] == "not needed", R.stages(li)[2]
assert R.blockers(li) == [], [(b["kind"], [c.text[:60] for c in b["claims"]]) for b in R.blockers(li)]  # easy: nothing blocks launch
assert "payment" not in {b["kind"] for g in lib.values() for b in R.blockers(g)}  # "Cost: Free" is not a payment blocker
assert R.stages(lib["pipedrive"])[2]["time"] == "21 business days", R.stages(lib["pipedrive"])[2]
assert R.stages(gm)[2]["time"] == "Varies"  # "2-3 business days ... several weeks": no single number
assert "GMAIL_CLIENT_ID=" in R.env_example(gm) and gm.composio["redirect_uri"] in R.env_example(gm)
assert R.freshness(li, date(2027, 6, 1))["level"] == "stale" and R.freshness(li, date(2026, 11, 1))["level"] == "fresh"
# semantic check status: an old guide with no verdicts "predates it"; a new one where the check ran with nothing to
# judge (every claim uncertain) must not be shown as old; verdicts alone still count for guides saved before the flag
assert not R.evidence_summary(li)["semantic"]
ran_empty = R.evidence_summary(li.model_copy(update={"semantic_checked": True}))
assert ran_empty["semantic"] and ran_empty["judged"] == 0, ran_empty
judged = li.model_copy(deep=True)
next(c for c in judged.approval if c.tag == "sourced").support = "partial"
assert R.evidence_summary(judged)["semantic"] and R.evidence_summary(judged)["judged"] == 1
for g in lib.values():  # every library guide renders on the web page and as Markdown
    T.get_template("guide.md").render(g=g)
    assert R.troubleshooting(g) and R.comparison(g)["rows"]

# light browser mode (small hosts): login walls, fields and links come from the HTML alone
from app.browser import LINK_WORDS, _Page  # noqa: E402
lp = _Page("https://x.dev/start")
lp.feed('<html><head><title>Sign in</title><script>var a=1</script></head><body><h1>Welcome</h1>'
        '<input name="email" type="email"><input type="password" aria-label="Password"><input type="hidden" name="csrf">'
        '<a href="/signup">Create account</a><a href="https://x.dev/docs/oauth">OAuth docs</a></body></html>')
assert lp.title == "Sign in" and "var a" not in " ".join(lp.text) and "Welcome" in lp.text
assert lp.fields == ["email (email)", "Password (password)"], lp.fields
assert {"text": "Create account", "url": "https://x.dev/signup"} in lp.links and all(LINK_WORDS.search(l["text"] + l["url"]) for l in lp.links)

# live-generated guides + full FastAPI app routes in isolated local storage
import os  # noqa: E402
import tempfile  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import main as M, pipeline as P  # noqa: E402

live_lib = {p.stem.removeprefix("live-"): Guide.model_validate_json(p.read_text()) for p in Path("verification").glob("live-*.json")}
assert {"github", "shopify"} <= set(live_lib), list(live_lib)
for g in live_lib.values():
    T.get_template("guide.md").render(g=g)
    assert R.troubleshooting(g) and R.comparison(g)["rows"]

old_dir, old_bucket = P.DATA_DIR, os.environ.pop("BUCKET", None)
try:
    with tempfile.TemporaryDirectory() as tmp:
        P.DATA_DIR = Path(tmp)
        with TestClient(M.app) as client:
            home = client.get("/")
            assert home.status_code == 200
            for slug in list(lib) + list(live_lib):
                assert slug in home.text, slug
                assert client.get(f"/guides/{slug}").status_code == 200, slug
                assert client.get(f"/guides/{slug}.md").status_code == 200, slug
                env_res = client.get(f"/guides/{slug}/env")
                assert env_res.status_code == 200 and "CLIENT_ID=" in env_res.text, slug
            assert client.get("/verification").status_code == 200
            # the library-only (Vercel) deployment still opens saved guides by name or website, without API calls
            for typed, slug in [("Gmail", "gmail"), ("GMAIL", "gmail"), ("gmail.com", "gmail"), ("https://mail.google.com/", "gmail"),
                                ("https://www.slack.com/apps", "slack"), ("app.hubspot.com", "hubspot"), ("Zoom", ""), ("zoom.us", "")]:
                assert M.library_match(typed) == slug, (typed, M.library_match(typed))
            assert client.get("/health").text == "ok"
            for shot in Path("verification/shots").glob("*/*.png"):
                res = client.get(f"/files/shots/{shot.parent.name}/{shot.name}")
                assert res.status_code == 200 and res.content.startswith(b"\x89PNG"), shot
finally:
    P.DATA_DIR = old_dir
    if old_bucket is not None:
        os.environ["BUCKET"] = old_bucket

print("ok")
