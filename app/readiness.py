"""What a guide means for launch: stages to production, blockers, who does what, config snippets, troubleshooting.
Everything here is derived by code from a saved guide (no model calls), so it works for every guide in the library and
carries each claim's evidence tag through unchanged."""
import re
from datetime import date, datetime
from urllib.parse import urlparse

from app.guide import Claim, Guide

# ---------- blockers: what can stop or slow a launch ----------

# kind -> (label shown, pattern over a claim's label + text, who resolves it)
BLOCKERS = [
    ("security", "Security assessment", r"security (assessment|review)|CASA|penetration|pen[- ]test|letter of assessment", "a third-party assessor you pay"),
    ("payment", "Payment or paid plan", r"paid plan|\bfee\b|\bcost\b.*\$|\$\s?\d|pricing tier|subscription required|enterprise plan|partner program", "your billing owner"),
    ("review", "Manual app review", r"app review|review (process|team)|submit(ted)? (it |the app )?for review|verification|marketplace (listing|review)|approval", "the provider's review team"),
    ("cap", "Install cap before review", r"install cap|\b\d+\s*(installs|workspaces|accounts|users|portals)\b|test users|user cap|limited to \d+", "passing review"),
    ("limits", "Reduced limits until reviewed", r"throttl|reduced (rate |api )?limits?|lower (rate |api )?limits?|limits? until (reviewed|listed)|rate.?limit\w*.{0,60}(unlisted|unreviewed|non-marketplace|outside)", "passing review or listing"),
    ("account", "Separate developer/partner account", r"developer account|partner account|app developer account|developer portal account", "you"),
    ("domain", "Verified domain or legal pages", r"verified domain|domain verification|privacy policy|terms of service|homepage", "you"),
]

# a claim that says the blocker is absent ("Cost: Free", "connect immediately without review") is not a blocker
NONE_FOUND = re.compile(r"\b(no|none|not)\b.{0,30}\b(cap|limit|found|required|review|needed|fee|charge)\b|no install cap|none found|"
                        r"no cap found|\bfree\b|does(n't| not) charge|without (any )?(platform )?(review|approval)|immediately|"
                        r"standard rate limits apply|customer workspace|workspace admin", re.I)
DURATION = re.compile(r"((?:\d+(?:\s*(?:-|–|to)\s*\d+)?\+?|several|a few|few|many)\s*(?:business |working )?(?:hours?|days?|weeks?|months?))", re.I)


def duration(c: Claim | None) -> str:
    """The wait a claim states, only when it states exactly one ("Up to 21 business days"). A sentence with several
    durations ("brand check 2-3 days, full review several weeks") gets "Varies": the page shows the sentence itself
    rather than a number we picked out of it."""
    if not c:
        return ""
    found = DURATION.findall(f"{c.label}. {c.text}")
    return found[0] if len(found) == 1 else ("Varies" if found else "")


def blockers(g: Guide) -> list[dict]:
    """One entry per kind of blocker found in the approval, prerequisites, pitfalls and flags, with the claims behind it."""
    found, used = [], set()
    pool = [*g.approval, *g.prerequisites, *g.pitfalls]
    for kind, label, pattern, owner in BLOCKERS:
        rx = re.compile(pattern, re.I)
        hits = [c for c in pool if rx.search(f"{c.label} {c.text}") and not NONE_FOUND.search(f"{c.label} {c.text}")]
        flagged = [f for f in g.flags if rx.search(f)]
        if hits or flagged:
            shown = [c for c in hits if id(c) not in used][:2]  # each claim is shown under one blocker only
            used.update(id(c) for c in shown)
            found.append({"kind": kind, "label": label, "owner": owner, "claims": shown, "flags": flagged})
    return found


def approval_claim(g: Guide, *words: str) -> Claim | None:
    """The approval claim whose label contains any of the words (Wait, When required, Install cap...)."""
    return next((c for c in g.approval if any(w.lower() in c.label.lower() for w in words)), None)


def review_required(g: Guide, found: list[dict]) -> bool:
    kinds = {b["kind"] for b in found}
    return g.difficulty != "easy" and bool(kinds & {"review", "security", "cap", "limits"})


# ---------- stages: from nothing to production ----------

def stages(g: Guide) -> list[dict]:
    """Four launch stages. status is a plain fact about the path (who, how long, what blocks), not the reader's progress;
    the page tracks the reader's own progress in their browser."""
    found = blockers(g)
    needs_review = review_required(g, found)
    wait = approval_claim(g, "wait")
    when = approval_claim(g, "when required")
    you_steps = [s for s in g.steps if s.actor == "you"]
    c = g.composio or {}
    managed = bool(c.get("managed"))
    blocking = [b for b in found if b["kind"] in ("security", "review", "cap", "limits", "payment")]
    return [
        {"key": "created", "title": "OAuth app created",
         "what": f"You have a {g.app_name} client ID and secret.",
         "who": "You (needs your login)" if you_steps else "Agent + you",
         "time": g.dev_time.label or "unknown", "claim": g.dev_time,
         "steps": len(g.steps), "status": "required" if not managed else "optional"},
        {"key": "configured", "title": "OAuth configuration complete",
         "what": "Redirect URI set to Composio's, scopes chosen, Composio auth config created and a test connection works.",
         "who": "Agent prepares values · you paste them",
         "time": "10-20 min", "claim": None, "status": "required" if not managed else "optional"},
        {"key": "review", "title": "Provider verification",
         "what": ((wait or when).text if (wait or when) else "Review or verification is needed before broad distribution.") if needs_review
                 else "The guide found no review needed before any customer can connect.",
         "who": "Provider's review team (you submit)" if needs_review else "Nobody",
         "time": (duration(wait) or "see Getting approved") if needs_review else "—",
         "claim": wait if needs_review else None, "status": "required" if needs_review else "not needed"},
        {"key": "production", "title": "Production-ready",
         "what": "Any customer can connect, without install caps or reduced limits.",
         "who": "—", "time": g.launch_time.label or "unknown", "claim": g.launch_time,
         "blocked_by": [b["label"] for b in blocking], "status": "gated by review" if blocking and needs_review else "reachable"},
    ]


# ---------- handoff: what an agent can do, what needs a human ----------

def handoff(g: Guide) -> dict:
    """Split the work: agent-doable tasks, tasks behind the developer's login, and human-only gates."""
    found = {b["kind"]: b for b in blockers(g)}
    agent = [s.label or s.text[:60] for s in g.steps if s.actor == "agent"]
    agent += ["Draft the app name, description and redirect URI values", "Generate the .env file and Composio auth config call",
              f"Write the email to {g.app_name} developer support", "Re-run this research when the provider's docs change"]
    login = [{"label": s.label or s.text[:60], "url": s.url} for s in g.steps if s.actor == "you"]
    human = []
    if "review" in found:
        human.append(("Manual approval", "Submitting for review and answering reviewer questions needs you."))
    if "security" in found:
        human.append(("Security assessment", "A third-party assessment must be scheduled and paid for by your company."))
    if "payment" in found:
        human.append(("Payment", "A paid plan, fee or partner program needs your billing owner."))
    if "account" in found:
        human.append(("Developer account", "Signing up for a separate developer or partner account needs a person."))
    if "domain" in found:
        human.append(("Domain and legal pages", "You must own the domain and publish privacy policy / terms pages."))
    return {"agent": list(dict.fromkeys(agent)), "login": login, "human": human, "consoles": consoles(g)}


def consoles(g: Guide) -> list[dict]:
    """Direct links to the provider's developer pages, from the steps, deduplicated by page."""
    seen, out = set(), []
    for s in g.steps:
        if s.url and s.url not in seen:
            seen.add(s.url)
            p = urlparse(s.url)
            out.append({"label": s.label or p.netloc, "url": s.url, "host": p.netloc.removeprefix("www.")})
    return out[:6]


# ---------- config snippets ----------

def env_name(g: Guide) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", (g.composio.get("toolkit") or g.slug).upper()).strip("_")


def env_example(g: Guide) -> str:
    """A .env.example for this provider. Values come from Composio's toolkit facts; secrets are left blank."""
    c, p = g.composio or {}, env_name(g)
    scopes = " ".join(c.get("default_scopes") or [])
    redirect = c.get("redirect_uri") or f"https://your-app.example.com/oauth/{g.slug}/callback"
    lines = [f"# {g.app_name} OAuth app (from OAuth App Guides, {g.generated_at[:10]})",
             "# Never commit the filled-in copy of this file.",
             f"{p}_CLIENT_ID=", f"{p}_CLIENT_SECRET=",
             f"{p}_REDIRECT_URI={redirect}"]
    if scopes:
        lines.append(f'{p}_SCOPES="{scopes}"')
    if c.get("authorize_url"):
        lines.append(f"{p}_AUTHORIZE_URL={c['authorize_url']}")
    if c.get("token_url"):
        lines.append(f"{p}_TOKEN_URL={c['token_url']}")
    lines += ["", "# Composio: the auth config that holds the client ID and secret above",
              "COMPOSIO_API_KEY=", f"COMPOSIO_{p}_AUTH_CONFIG_ID=ac_..."]
    return "\n".join(lines)


def redirect_snippets(g: Guide) -> list[dict]:
    """Where the redirect URI goes, as copyable snippets: the provider form, Composio, and a self-hosted callback."""
    c = g.composio or {}
    uri, p = c.get("redirect_uri") or "", env_name(g)
    out = []
    if uri:
        out.append({"title": f"In {g.app_name}'s app settings (Redirect / Callback URL field)", "lang": "text", "code": uri})
    out.append({"title": "Composio auth config (Python)", "lang": "python", "code":
                "import os\nfrom composio import Composio\n\ncomposio = Composio()\nauth_config = composio.auth_configs.create(\n"
                f'    toolkit="{c.get("toolkit") or g.slug}",\n    options={{\n        "type": "use_custom_auth",\n        "auth_scheme": "OAUTH2",\n'
                f'        "credentials": {{\n            "client_id": os.environ["{p}_CLIENT_ID"],\n'
                f'            "client_secret": os.environ["{p}_CLIENT_SECRET"],\n        }},\n    }},\n)\nprint(auth_config.id)  # ac_...'})
    if c.get("authorize_url"):
        out.append({"title": "If you run the OAuth flow yourself (authorize URL)", "lang": "text", "code":
                    f"{c['authorize_url']}?client_id=${p}_CLIENT_ID&redirect_uri=${p}_REDIRECT_URI"
                    f"&response_type=code&scope=${p}_SCOPES&state=<random>"})
    return out


# ---------- troubleshooting ----------

def troubleshooting(g: Guide) -> list[dict]:
    """Common OAuth errors, filled in with this provider's values. General OAuth 2.0 behaviour (RFC 6749), not taken
    from the provider's docs; the page labels it that way."""
    c = g.composio or {}
    uri = c.get("redirect_uri") or "your redirect URI"
    reviewed = [s.label for s in g.scopes if s.review in ("review", "restricted")]
    found = {b["kind"] for b in blockers(g)}
    items = [
        {"error": "redirect_uri_mismatch / invalid redirect", "why": "The redirect URI in the request doesn't exactly match one registered on the app.",
         "fix": f"Register exactly {uri} (same scheme, host, path and trailing slash) in {g.app_name}'s app settings."},
        {"error": "invalid_client / client not found", "why": "Wrong client ID or secret, a secret that was rotated, or an app that was deleted.",
         "fix": f"Copy the client ID and secret again from {g.app_name}'s console into your Composio auth config; check for stray spaces."},
        {"error": "invalid_scope", "why": "A requested scope doesn't exist, isn't enabled on the app, or needs approval first.",
         "fix": ("These scopes need review before strangers can grant them: " + ", ".join(reviewed[:5]) + ".") if reviewed
                else "Request only the scopes listed under Permissions and enable them on the app if its form has a scopes section."},
        {"error": "access_denied", "why": "The user clicked Cancel, or an admin policy blocks unapproved apps in their workspace.",
         "fix": "Ask the user to retry; for workspace tools, ask their admin to allow the app."},
        {"error": "invalid_grant / token expired", "why": "The authorization code was reused or expired, or the refresh token was revoked.",
         "fix": "Start the connection again; Composio refreshes tokens automatically when the provider issues refresh tokens."},
    ]
    if found & {"review", "security"}:
        items.append({"error": "\"This app isn't verified\" or a similar warning", "why": "The app hasn't passed the provider's review yet.",
                      "fix": "Expected before approval. Test with your own or listed test accounts until review is done."})
    if "cap" in found:
        items.append({"error": "Install limit reached", "why": "Unreviewed apps can only be installed by a limited number of accounts.",
                      "fix": "Submit for review or listing; see Getting approved."})
    return items


# ---------- managed vs own app ----------

def comparison(g: Guide) -> dict:
    """Composio's managed OAuth app versus your own, for this provider."""
    c = g.composio or {}
    managed = bool(c.get("managed"))
    needs_review = review_required(g, blockers(g))
    rows = [
        ("Available today", "Yes" if managed else "No: Composio has no managed app for " + g.app_name, "After you create it"),
        ("Setup time", "Minutes" if managed else "—", g.dev_time.label or "see steps"),
        ("Time until any customer can connect", "Now" if managed else "—", g.launch_time.label or "see Getting approved"),
        ("Name on the consent screen", "Composio's", "Yours" + (" (after verification)" if needs_review else "")),
        ("Scopes", "Composio's defaults", "Any scope the provider allows you"),
        ("Provider review", "Already handled by Composio" if managed else "—", "Yours to pass" if needs_review else "None found"),
        ("Credentials you must secure", "None", "Client ID and secret"),
    ]
    advice = ("Start with Composio's managed app to ship now, and create your own when you need your brand on the consent screen "
              "or scopes beyond the defaults." if managed else
              f"You need your own {g.app_name} app: there's no managed one to fall back on.")
    return {"managed": managed, "rows": rows, "advice": advice}


# ---------- freshness ----------

def freshness(g: Guide, today: date | None = None) -> dict:
    """How old the research is. Providers change rules; old guides should be re-run before you plan around them."""
    try:
        made = datetime.fromisoformat(g.generated_at).date()
    except ValueError:
        return {"days": None, "level": "unknown", "text": "Research date unknown"}
    days = ((today or date.today()) - made).days
    level = "fresh" if days <= 30 else "aging" if days <= 90 else "stale"
    text = {"fresh": "Researched recently", "aging": "Over a month old: check uncertain claims",
            "stale": "Over 3 months old: regenerate before relying on it"}[level]
    return {"days": days, "level": level, "text": text, "date": made.isoformat()}


def evidence_summary(g: Guide) -> dict:
    """Counts for the evidence bar: tags, plus the semantic check's verdicts when it ran. Guides saved before the
    semantic_checked flag existed count as checked when they carry any verdict."""
    from app.guide import claims
    cs = list(claims(g))
    tags = {t: sum(c.tag == t for c in cs) for t in ("tested", "sourced", "uncertain")}
    support = {s: sum(c.support == s for c in cs) for s in ("supported", "partial", "unsupported")}
    judged = sum(support.values())
    return {"total": len(cs), **tags, "support": support, "judged": judged,
            "semantic": bool(getattr(g, "semantic_checked", False) or judged)}
