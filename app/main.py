"""Web app: library, live generation over SSE, and shareable guide pages."""
import asyncio
import json
import logging
import os
import re
import time
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from app import pipeline, readiness
from app.guide import claims, resolve, slugify, verdict

app = FastAPI()
NEEDED_KEYS = ("GEMINI_API_KEY", "COMPOSIO_API_KEY")
# Vercel runs the app as short-lived serverless functions: fine for the library, but a live run needs one long-lived
# process (a 3-5 minute background job, in-memory progress streamed over SSE, and a headless browser). So the Vercel
# deployment is library-only; the Docker image runs everything. LIVE_ON_VERCEL=1 overrides this, at your own risk.
LIBRARY_ONLY = bool(os.environ.get("VERCEL")) and not os.environ.get("LIVE_ON_VERCEL")
if os.environ.get("VERCEL"):
    pipeline.seed_library()  # /tmp starts empty on every cold start; the startup event isn't guaranteed to run there


def missing_keys() -> list[str]:
    return [k for k in NEEDED_KEYS if not os.environ.get(k)]


@app.on_event("startup")
def startup():
    n = pipeline.seed_library()
    if n:
        logging.warning("Seeded the local library with %d audited guides from verification/", n)
    if missing_keys():
        logging.warning("Live research is off until these are set in .env: %s", ", ".join(missing_keys()))
    elif not LIBRARY_ONLY:
        asyncio.get_event_loop().create_task(check_models())


async def check_models():
    """Log whether the Gemini key works with each model a run may use (status and Google's message, never the key).
    A bad key or an exhausted quota otherwise only shows up as a run that ends with no guide."""
    from app.agent import FALLBACK_MODELS, MODEL
    key = os.environ.get("GEMINI_API_KEY", "")
    async with httpx.AsyncClient(timeout=30) as client:
        for m in [MODEL, *FALLBACK_MODELS]:
            try:
                r = await client.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                                      headers={"x-goog-api-key": key}, json={"contents": [{"parts": [{"text": "ok"}]}]})
                msg = "ok" if r.status_code == 200 else r.json().get("error", {}).get("message", "")[:140]
                logging.warning("Model check %s: HTTP %s %s", m, r.status_code, msg)
            except Exception as e:
                logging.warning("Model check %s: %s", m, type(e).__name__)


T = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))
T.env.filters["domain"] = lambda u: urlparse(u).netloc.removeprefix("www.")
# agents write commands as `hs project upload`; show them as code (escaped first, so nothing else becomes HTML)
T.env.filters["ticks"] = lambda s: Markup(re.sub(r"`([^`\n]{1,120})`", r"<code>\1</code>", str(escape(s))))


def weeks(label: str | None) -> float | None:
    """The longest wait a time label states, in weeks ("2-3 weeks" -> 3, "Same day" -> 0), for the library's
    time-to-launch bars. None when the label states no time we can read."""
    s = (label or "").lower()
    per = {"minute": 1 / 10080, "hour": 1 / 168, "day": 1 / 7, "week": 1.0, "month": 4.3}
    # in "2-3 weeks" only the upper bound sits next to its unit, so the longest wait is what this finds
    found = [float(n) * per[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*(?:business |working )?(minute|hour|day|week|month)s?", s)]
    if found:
        return max(found)
    return 0.0 if re.search(r"immediate|same day|instant|\bnow\b", s) else None


T.env.filters["weeks"] = weeks
AUDITED = {"linear", "slack", "hubspot", "gmail", "pipedrive"}  # checked claim by claim, see VERIFICATION.md
T.env.globals.update(verdict=verdict, claims=claims, audited=AUDITED, R=readiness)
DAILY_CAP = int(os.environ.get("DAILY_CAP", "30"))
RUNS: dict[str, dict] = {}   # slug -> {"name", "events", "done", "started", "task"}; one instance, so memory is the truth
ACTIVE: str | None = None    # slug of the one live run allowed at a time
ORDER = {"easy": 0, "medium": 1, "hard": 2}
TRY = ["Notion", "Strava", "Zoom", "Asana", "Dropbox", "Calendly"]  # one-click examples on the home page


def page(request, template, status=200, **ctx):
    """Render a template; every page and error message goes through here."""
    return T.TemplateResponse(request, template, ctx, status_code=status)


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    """The library (easiest first) and the box to research a new app."""
    guides = sorted(pipeline.list_guides(), key=lambda g: (ORDER[g.difficulty], g.app_name.lower()))
    have = {g.slug for g in guides}
    try_apps = [a for a in TRY if slugify(a) not in have][:3]
    return page(request, "home.html", guides=guides, try_apps=[] if LIBRARY_ONLY else try_apps, missing=missing_keys(),
                library_only=LIBRARY_ONLY,
                active=ACTIVE and RUNS.get(ACTIVE, {}).get("name"), active_slug=ACTIVE)


@app.post("/generate")
async def generate(request: Request, app_input: str = Form("", alias="app")):
    """Start a live run, unless the input is bad, the guide already exists, a run is going, or today's cap is used up."""
    return await start(request, app_input, force=False)


@app.post("/guides/{slug}/regenerate")
async def regenerate(request: Request, slug: str):
    """Research a saved guide again (provider docs change). The old guide stays up until the new one is saved."""
    g = await asyncio.to_thread(pipeline.load_guide, slugify(slug))
    if not g:
        return page(request, "message.html", 404, title="Guide not found", text="Generate it from the home page.")
    return await start(request, g.app_name if g.composio else (g.website or g.app_name), force=True)


def library_match(query: str) -> str:
    """The slug of a saved guide that a typed name or website refers to, without any API call: the name itself, or the
    site's main word ("gmail.com" -> gmail, "https://www.slack.com/apps" -> slack, "mail.google.com" -> gmail)."""
    host = (urlparse(query if "://" in query else f"https://{query}").hostname or "").removeprefix("www.") if "." in query else ""
    words = [w for w in host.split(".")[:-1] if w not in {"app", "api", "developers", "developer", "docs", "com", "co"}]
    candidates = [slugify(query), *(slugify(w) for w in words), *(slugify(a + b) for a, b in zip(words, words[1:]))]
    if {"mail", "google"} <= set(words):
        candidates.append("gmail")
    return next((c for c in candidates if c and pipeline.load_guide(c)), "")


async def start(request: Request, app_input: str, force: bool):
    global ACTIVE
    query = app_input.strip()
    if not query or len(query) > 80 or not re.fullmatch(r"[\w .:/&+\-]+", query):
        return page(request, "message.html", 400, title="Try another name",
                    text="Enter an app name or website, up to 80 characters.")
    if LIBRARY_ONLY:
        if slug := library_match(query):  # "Gmail", "gmail.com" or "https://mail.google.com" still open the saved guide
            return RedirectResponse(f"/guides/{slug}", 303)
        return page(request, "message.html", 503, title="Live research is off on this deployment",
                    text=f"There's no guide for {query} in this hosted library yet, and this Vercel deployment can't research "
                         "new apps: a live run needs one long-running server (a 3-5 minute job, live progress and a headless "
                         "browser). Run it locally or from the Docker image to research it.",
                    link="https://github.com/sid1651/oauth-app-guides#run-it-yourself", link_text="How to run it")
    if missing_keys():
        return page(request, "message.html", 503, title="Live research is not set up",
                    text=f"Add {' and '.join(missing_keys())} to the .env file and restart the server. "
                         "The library guides work without them.", link="/", link_text="Back to the library")
    async with httpx.AsyncClient(timeout=15) as client:
        facts = await resolve(query, client)
    name, slug = pipeline.name_and_slug(query, facts)
    if not slug:
        return page(request, "message.html", 400, title="Try another name", text="That name has no letters or digits.")
    if slug in RUNS and not RUNS[slug]["done"]:
        return RedirectResponse(f"/live/{slug}", 303)
    if not force and await asyncio.to_thread(pipeline.load_guide, slug):
        return RedirectResponse(f"/guides/{slug}", 303)
    if ACTIVE:
        return page(request, "message.html", 429, title="One guide at a time",
                    text=f"The agents are researching {RUNS[ACTIVE]['name']} right now.", link=f"/live/{ACTIVE}", link_text="Watch it live")
    if not await asyncio.to_thread(pipeline.take_daily_slot, DAILY_CAP):
        return page(request, "message.html", 429, title="Daily limit reached",
                    text=f"This demo generates up to {DAILY_CAP} new guides a day. The library is still open.")
    ACTIVE = slug
    run = RUNS[slug] = {"name": name, "events": [], "done": False, "started": int(time.time())}

    async def go():
        """The run itself, as a background task so it outlives the request."""
        global ACTIVE
        try:
            await pipeline.run(query, run["events"].append, facts)
        except Exception as e:  # the page must always learn the run ended
            logging.exception("guide run for %s failed", name)
            run["events"].append({"kind": "error", "text": f"The run failed ({type(e).__name__}: {str(e)[:160]}). Try again in a minute."})
        finally:
            run["done"], ACTIVE = True, None

    run["task"] = asyncio.create_task(go())  # not tied to the request: closing the tab never stops a run
    return RedirectResponse(f"/live/{slug}", 303)


@app.get("/live/{slug}", response_class=HTMLResponse)
def live(request: Request, slug: str):
    """The page that shows a run's progress; sends you to the guide if the run already finished."""
    if slug in RUNS:
        return page(request, "live.html", slug=slug, name=RUNS[slug]["name"], started=RUNS[slug]["started"])
    if pipeline.load_guide(slug):
        return RedirectResponse(f"/guides/{slug}", 303)
    return page(request, "message.html", 404, title="No run here",
                text="This run isn't active (the server may have restarted). Start it again from the home page.")


@app.get("/live/{slug}/events")
async def events(request: Request, slug: str):
    """Server-sent events for a run: every progress line so far, then new ones as they arrive."""
    run = RUNS.get(slug)
    if not run:
        return PlainTextResponse("", 404)
    start = int(request.headers.get("last-event-id", "-1")) + 1  # EventSource resends this on reconnect

    async def stream():
        """Replay from where the browser left off, then send new lines until the run ends. If the connection drops,
        the browser reconnects with Last-Event-ID and nothing is lost."""
        i = start
        while True:
            while i < len(run["events"]):
                yield f"id: {i}\ndata: {json.dumps(run['events'][i])}\n\n"
                i += 1
            if run["done"]:
                yield "event: end\ndata: {}\n\n"
                return
            await asyncio.sleep(0.5)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/guides/{name}")
def guide(request: Request, name: str):
    """A guide as a web page, or as Markdown when the name ends in .md."""
    md = name.endswith(".md")
    g = pipeline.load_guide(slugify(name.removesuffix(".md")))
    if not g:
        text = ("This hosted demo only has the guides in its library. Pick one there, or run the app locally to research "
                "a new one." if LIBRARY_ONLY else "Research it from the home page to create it.")
        return page(request, "message.html", 404, title="Guide not found", text=text)
    if md:
        return PlainTextResponse(T.get_template("guide.md").render(g=g), media_type="text/markdown; charset=utf-8")
    return page(request, "guide.html", g=g)


@app.get("/files/{path:path}")
def files(path: str):
    """Screenshots and icons saved in local mode."""
    try:
        p = pipeline._local(path)
    except ValueError:
        return PlainTextResponse("", 404)
    return FileResponse(p) if pipeline.local_mode() and p.is_file() else PlainTextResponse("", 404)


@app.get("/verification", response_class=PlainTextResponse)
def verification():
    """How the library was audited (VERIFICATION.md), so the "Audited" badge links to something in this deployment."""
    return PlainTextResponse((pipeline.ROOT / "VERIFICATION.md").read_text(), media_type="text/markdown; charset=utf-8")


@app.get("/guides/{name}/env")
def env_file(name: str):
    """The guide's .env.example as a download."""
    g = pipeline.load_guide(slugify(name))
    if not g:
        return PlainTextResponse("", 404)
    return PlainTextResponse(readiness.env_example(g) + "\n", headers={"Content-Disposition": f'attachment; filename="{g.slug}.env.example"'})


@app.get("/health")  # not /healthz: Cloud Run reserves paths ending in "z"
def health():
    return PlainTextResponse("ok")
