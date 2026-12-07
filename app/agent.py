"""The research team: a lead writer (the orchestrator) and three specialists, all researching through Composio tools."""
import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable, Literal

import httpx
from composio import Composio, SESSION_PRESET_DIRECT_TOOLS
from deepagents import create_deep_agent
from langchain.agents.middleware import (ModelCallLimitMiddleware, ModelFallbackMiddleware, ModelRetryMiddleware,
                                         ToolCallLimitMiddleware)
from langchain.agents.structured_output import ToolStrategy
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import GoogleAPIError, GoogleInvalidRequestError, GoogleRateLimitError

from pydantic import BaseModel, Field

from app import browser
from app.guide import (BROKEN, ApprovalFindings, Claim, GuideDraft, PortalFindings, SetupFindings, apply_verdicts, check_links,
                       norm, sourced_by_page)

MODEL = os.environ.get("MODEL", "gemini-3.8-flash")  # won a Flash-vs-Pro comparison on Gmail (VERIFICATION.md)
PAGE_CHARS = 12000  # how much of a page an agent sees, and what the evidence gate checks against
# Fallback models, tried in order when MODEL is rate-limited or overloaded (429/503). A free-tier Gemini key allows only
# 20 requests per day per model and one guide takes ~40 calls, so the chain is what lets a free key finish a guide; each
# model has its own daily quota. With billing on, the fallbacks are rarely used. Set FALLBACK_MODELS= (empty) to disable.
FALLBACK_MODELS = [m.strip() for m in os.environ.get(
    "FALLBACK_MODELS", "gemini-3-flash-preview,gemini-2.5-flash,gemini-3.1-flash-lite,gemini-flash-lite-latest").split(",") if m.strip() and m.strip() != MODEL]
# Gemini occasionally rejects a valid call with 400 INVALID_ARGUMENT; the same call then succeeds. Rate limits and overloads
# also pass. Retry all three with backoff (5s, 10s, 20s, 40s), and if a call keeps failing let that agent continue with an
# error note instead of killing the whole run.
RETRY = ModelRetryMiddleware(max_retries=4, retry_on=(GoogleInvalidRequestError, GoogleRateLimitError, GoogleAPIError),
                             on_failure="continue", initial_delay=5, max_delay=60)


def resilience() -> list:
    """Retry outermost; inside each attempt, try MODEL and then the fallback model."""
    if not FALLBACK_MODELS:
        return [RETRY]
    return [RETRY, ModelFallbackMiddleware(*(ChatGoogleGenerativeAI(model=m, max_retries=1) for m in FALLBACK_MODELS))]


@dataclass
class Ctx:
    """Per-run state shared by the tools and the pipeline."""
    name: str
    facts: dict
    checks: list[Claim]
    emit: Callable[[dict], None]
    upload: Callable[[bytes], str]        # screenshot png -> our public url
    seen: dict[str, str] = field(default_factory=dict)  # url read or returned by search -> text seen there
    browsed: set[str] = field(default_factory=set)   # urls the browser actually opened
    shots: dict[str, str] = field(default_factory=dict)  # our screenshot url -> page it shows


def _session():
    """A Composio session with exactly the tools the agents use (direct-tools preset: no tool search or auth prompts).
    The browser is local (app/browser.py): Composio retired BROWSER_TOOL (HTTP 410 since its 20261111 version)."""
    return Composio().sessions.create(
        user_id="oauth-guide-bot", session_preset=SESSION_PRESET_DIRECT_TOOLS,
        toolkits=["composio_search"],
        tools={"composio_search": ["COMPOSIO_SEARCH_WEB", "COMPOSIO_SEARCH_FETCH_URL_CONTENT"]})


def _tools(ctx: Ctx, session, who: str):
    """Tools are built per specialist so every progress line says who is working."""
    say = lambda text, url="": ctx.emit({"kind": "line", "who": who, "text": text, "url": url})

    async def call_tool(slug, args):
        """Run one Composio tool through the session (the SDK is synchronous, so off the event loop)."""
        result = await asyncio.to_thread(session.execute, slug, arguments=args)
        if result.error:
            raise RuntimeError(str(result.error)[:300])
        return result.data or {}

    @tool
    async def web_search(query: str) -> str:
        """Search the web. Returns result URLs with snippets. The 'summary' is a lead, never a citable source."""
        say(f"searching “{query}”")
        try:
            found = await call_tool("COMPOSIO_SEARCH_WEB", {"query": query})
        except Exception as e:
            return f"search failed: {e}"
        results = [{"url": c.get("url", ""), "title": c.get("title", ""), "snippet": (c.get("snippet") or "")[:300]}
                   for c in found.get("citations") or []]
        for r in results:  # a cited result counts as seen, with its snippet as the text the agent saw
            if r["url"]:
                ctx.seen[r["url"]] = ctx.seen.get(r["url"], "") + " " + r["snippet"]
        return json.dumps({"summary": (found.get("answer") or "")[:1500], "results": results})

    @tool
    async def read_page(url: str) -> str:
        """Read the text of one web page (docs, help center, policy page)."""
        say("reading", url)
        async with httpx.AsyncClient() as http:
            status = (await check_links({url}, http)).get(url)
        if status in BROKEN:  # the fetch tool can serve a cached copy of a page that no longer exists
            return f"{url} no longer exists (HTTP {status}). Find the current page instead."
        try:
            fetched = await call_tool("COMPOSIO_SEARCH_FETCH_URL_CONTENT", {"urls": [url]})
            text = (fetched.get("results") or [{}])[0].get("text") or ""
        except Exception as e:
            return f"could not read {url}: {e}"
        if not text.strip():
            return f"{url} returned no readable text"
        ctx.seen[url] = text[:PAGE_CHARS]
        return f"URL: {url}\n\n{text[:PAGE_CHARS]}"

    @tool
    async def browse(url: str) -> str:
        """Open one public page in a real (headless) browser and report what a visitor sees: where it ended up (a redirect
        to a login wall shows here), the title, any form fields, the visible text, and the links worth following. It only
        looks: it never clicks, types or submits. To follow a link, call browse again with that link's URL."""
        say("opening browser at", url)
        try:
            v = await browser.view(url)
        except Exception as e:
            return f"browser failed: {type(e).__name__}: {str(e)[:200]}"
        out = v.summary()
        ctx.browsed.update(out["visited"])
        ctx.seen[v.final_url] = v.text[:PAGE_CHARS]  # what the browser saw also backs "sourced" claims
        say(f"browser: {'login wall' if v.login_wall else 'page loaded'} (HTTP {v.status}), {len(v.fields)} form field(s)", v.final_url)
        if v.screenshot:
            try:
                ours = await asyncio.to_thread(ctx.upload, v.screenshot)
                ctx.shots[ours] = v.final_url
                ctx.emit({"kind": "shot", "who": who, "url": ours, "page": v.final_url})  # live page shows it
            except Exception:
                pass  # a missing screenshot shouldn't fail the research
        return json.dumps(out)

    return web_search, read_page, browse


RULES = """
Evidence rules (strict):
- "sourced": source_url is the exact URL of a page you read with read_page, or a result URL from web_search whose snippet states the fact. The search summary is never a source.
- "tested": only what the browser itself experienced this run (a page loaded, a form asked for X, a button or plan gate was there), with source_url = a URL the browse tool listed in "visited". Policy text you merely read on a page is "sourced", not "tested".
- "uncertain": everything else: inferences, anything from memory, and any number (days, prices, user limits) without a source.
- Use the provider's own domains (docs, developer portal, help center) first. Use a third-party page only when official docs are silent, and never for numbers. Never invent or guess URLs.
- One fact per claim, plain words, no marketing language. Keep lists short: at most 8 steps and 6 items per other list, most important first."""


SETUP = """
You research how to create the OAuth app on {app}'s developer platform. From official docs find:
- which kind of app to create (e.g. public vs private, marketplace vs custom) and why;
- the developer console URL (portal_url);
- prerequisites: account type, separate developer account, paid plan or partner program, verified domain, privacy policy and terms URLs, logo, support email, demo video;
- ordered steps from signing in to the console until you have a client ID and secret (plus submitting for review if required). For each step: url = the console page where the step happens (it is behind a login, so it can't be a source); source_url = the docs page you read with read_page that describes the step, tagged "sourced" (never the console URL); and in fields only the form fields the docs show for that page, with what to enter (redirect URL = the ground-truth redirect URI; scopes only if the form has a scopes field). If the provider takes scopes in the authorization request instead of the form, say so in a pitfall: Composio sends them. Do not include Composio steps;
- pitfalls (things that silently break setup) and where to get help.
A step's actor is "agent" only if it needs no login to {app} (drafting text, preparing values); otherwise "you"."""

APPROVAL = """
You research what stands between a working {app} OAuth app and one that any customer can install:
- scopes: every needed scope that triggers review or counts as sensitive/restricted, plus at most 6 others (review: none, review, restricted, unknown). Cite the page that lists the scope;
- is app review, verification or a marketplace listing required, and when (always, above a user count, only for listing, only for some scopes)? Use approval claims labelled: When required, What's checked, Wait, Cost, Common rejections, Before approval (limits such as test users, token expiry, install caps);
- install_cap and unreviewed_limits (always answer both): how many accounts can install before review or listing, and what lower API limits or terms restrictions apply to apps that are not reviewed or listed, even after launch. Read the provider's page on app distribution or install limits, and make one search "{app} API changelog install limits rate limits unlisted OR unreviewed OR non-marketplace apps";
- pitfalls specific to review."""

PORTAL = """
You look at {app}'s public developer pages in a real browser, as a developer starting out would. Use browse at most 3 times:
first on the developer portal or docs landing page, then follow the developer signup or 'create app' link it lists (or the
console URL), and once more only if that adds something. The browser only looks; it never signs up or logs in.
Find out: whether developer signup is self-serve or 'contact sales'; whether it asks for a credit card or a paid plan; whether a separate developer account exists; where app creation starts.
Split what you report:
- observations: only what the browser itself experienced (the page's form asked for X, the console URL redirected to a login wall, a pricing gate appeared). Tag "tested", source_url = the "final_url" (or "requested") of that browse call.
- stated: what the pages say (requirements, policies, docs text). Tag "sourced", never "tested"."""

FOLLOW_UP = """
You answer one follow-up question from the lead researcher about {app}, using web_search and read_page on official docs.
Reply with short findings, each with its source_url and tag (sourced only for pages you read or search results whose snippet states it)."""

LEAD = """
You are the lead researcher. You write a setup guide a developer can follow and share without help.

Process:
1. Your FIRST reply must call the `task` tool three times in that same reply: subagent_type setup-researcher, approval-researcher and portal-explorer, each with a short brief naming {app} and its website. They run in parallel. Do not use write_todos, the file tools or general-purpose.
2. When all three have returned you may make at most one follow-up `task` call, only if the steps or the approval information are completely missing.
3. Then write the final guide.

Assembly rules:
- Copy tags and source_urls from the findings exactly. Never upgrade a tag. Only portal-explorer observations may be "tested", and never a step (no one logs in to the provider).
- If sources conflict, keep the official one and add an "uncertain" pitfall describing the conflict.
- If a specialist failed or found nothing, write its parts with tag "uncertain" and say what is unknown.
- difficulty rates the path until any customer can connect. easy = only a normal account, no review anywhere on that path. medium = any one of: a separate developer or partner account, review for any needed scope, review or listing needed for broad distribution, install or user caps or reduced limits until reviewed. hard = a mandatory security assessment, a paid program, or weeks of required review. difficulty_why: one or two sentences.
- approval: include the approval researcher's install_cap and unreviewed_limits, labelled "Install cap before review" and "Limits until reviewed".
- dev_time: time until the developer has a working app for their own testing. launch_time: time until any customer can connect, including review waits; if installs are capped or API limits are reduced until review, launch_time includes that review. Put a short range in each label (e.g. "15-30 min", "Same day", "4-8 weeks") and the explanation in text; unsourced numbers are "uncertain".
- flags: 0-4 short warnings (e.g. "Security assessment", "Developer account", "Marketplace review", "Paid plan").
- own_app_reasons: only reasons that apply to {app}: their own name on the consent screen (say so if {app} shows it only after verification), scopes beyond Composio's defaults, faster triggers, custom or regional instances. Own rate limits count only if the source says {app}'s limits are counted per app, client or project, and the claim must name that unit as the source states it; if limits are per user, token or customer account, leave this reason out. Downsides of owning an app (e.g. stricter limits until it is reviewed or listed) are pitfalls, not reasons.
- steps: from the setup findings. Use the ground-truth redirect URI. Do not add Composio steps; the page adds them.
- email_subject / email_body: a ready-to-send email to {app}'s developer support asking about OAuth app requirements, review and timelines for this use case, with [placeholders] for the sender's details.
- If {app} does not offer OAuth for third-party apps, say so in difficulty_why and app_type and describe the alternative."""

BUDGET = "\nBudget: at most 3 web_search and 4 read_page calls, then give your answer."


def build(ctx: Ctx):
    """The lead writer and its three specialists. Every prompt starts with the app's ground truth and ends with RULES."""
    session = _session()
    model = ChatGoogleGenerativeAI(model=MODEL, max_retries=1)  # the middleware retries with backoff
    c = ctx.facts
    ground = json.dumps({k: c.get(k) for k in ("toolkit", "auth_modes", "managed", "redirect_uri", "default_scopes",
                                               "authorize_url", "token_url", "app_url")} if c else {"composio_toolkit": None}, indent=1)
    checks = "\n".join(f"- {x.label}: {x.text}" for x in ctx.checks)
    about = (f"App: {ctx.name}. A developer is building an AI agent product and wants its users to connect their "
             f"{ctx.name} accounts through Composio, which needs an OAuth app registered with {ctx.name}.\n"
             f"Ground truth from Composio's API (use the redirect URI and scopes exactly):\n{ground}\n"
             f"Our own HTTP checks:\n{checks}\n")
    prompt = lambda body: about + body.format(app=ctx.name) + RULES
    s_search, s_read, _ = _tools(ctx, session, "setup researcher")
    a_search, a_read, _ = _tools(ctx, session, "approval researcher")
    _, _, p_browse = _tools(ctx, session, "portal explorer")
    f_search, f_read, _ = _tools(ctx, session, "follow-up researcher")
    subagents = [
        {"name": "setup-researcher", "model": model,
         "description": "Finds from official docs how to create an OAuth app on {app}: app type, console URL, ordered steps with field values, prerequisites, pitfalls, support.".format(app=ctx.name),
         "system_prompt": prompt(SETUP) + BUDGET, "tools": [s_search, s_read],
         "response_format": ToolStrategy(SetupFindings), "middleware": [*resilience(), ModelCallLimitMiddleware(run_limit=12)]},
        {"name": "approval-researcher", "model": model,
         "description": "Finds what it takes for a {app} OAuth app to be usable by any customer: which scopes trigger review, review process, waits, costs, rejection reasons, limits before approval.".format(app=ctx.name),
         "system_prompt": prompt(APPROVAL) + BUDGET, "tools": [a_search, a_read],
         "response_format": ToolStrategy(ApprovalFindings), "middleware": [*resilience(), ModelCallLimitMiddleware(run_limit=12)]},
        {"name": "portal-explorer", "model": model,
         "description": "Uses a real browser on {app}'s public developer pages: is signup self-serve, is a credit card or paid plan needed, where app creation starts, whether the console sits behind a login; takes screenshots.".format(app=ctx.name),
         "system_prompt": prompt(PORTAL), "tools": [p_browse],
         "response_format": ToolStrategy(PortalFindings),  # each browse launches a browser, so cap them
         "middleware": [*resilience(), ModelCallLimitMiddleware(run_limit=6), ToolCallLimitMiddleware(tool_name="browse", run_limit=3)]},
        # Replaces deepagents' built-in "general-purpose" helper, which the lead sometimes calls for a follow-up despite the
        # prompt. The built-in one had no retry/fallback, so one rate limit there failed the whole run (seen on Shopify).
        {"name": "general-purpose", "model": model,
         "description": "Answers one specific follow-up question about {app} from official docs (find a missing URL, step or rule).".format(app=ctx.name),
         "system_prompt": about + FOLLOW_UP.format(app=ctx.name) + RULES + BUDGET, "tools": [f_search, f_read],
         "middleware": [*resilience(), ModelCallLimitMiddleware(run_limit=8)]},
    ]
    return create_deep_agent(model=model, system_prompt=prompt(LEAD), subagents=subagents,
                             response_format=ToolStrategy(GuideDraft),
                             middleware=[*resilience(), ModelCallLimitMiddleware(run_limit=8)], name="oauth-guide")


# ---------- semantic check: a second, independent reading of every cited page ----------

class Verdict(BaseModel):
    i: int = Field(description="The claim's number")
    support: Literal["supported", "partial", "unsupported"]
    quote: str = Field("", description="The shortest exact passage copied from the page that backs the claim (max 200 characters); empty if unsupported")


class Verdicts(BaseModel):
    verdicts: list[Verdict]


JUDGE = """You check a developer guide against its sources. Below is the text of one web page and numbered claims that cite it.
For each claim decide, using ONLY this page text (not what you know):
- supported: the page states the claim, including every number, name and condition in it;
- partial: the core fact is on the page but a detail (a number, label, condition or qualifier) is not;
- unsupported: the page does not say it, or says something different.
For supported and partial, copy the shortest exact passage from the page that backs it, character for character.

PAGE ({url}):
\"\"\"
{page}
\"\"\"

CLAIMS:
{claims}"""


async def semantic_check(guide: GuideDraft, seen: dict[str, str], line) -> tuple[int, int] | None:
    """Judge every sourced claim against the page text the agents actually read. Unsupported claims become uncertain.
    Returns (claims judged, claims downgraded), or None when the check was skipped. A page we have no text for (or a
    failed call) is left as it was."""
    if os.environ.get("SEMANTIC_CHECK", "1") == "0":
        return None
    pages = {norm(u): t for u, t in seen.items() if t and t.strip()}
    try:
        make = lambda m: ChatGoogleGenerativeAI(model=m, max_retries=2, temperature=0).with_structured_output(Verdicts)
        judge = make(MODEL).with_fallbacks([make(m) for m in FALLBACK_MODELS]) if FALLBACK_MODELS else make(MODEL)
    except Exception as e:  # never lose a finished guide over the second check
        line(f"Semantic check skipped ({type(e).__name__})", "uncertain")
        return None
    sem = asyncio.Semaphore(4)

    async def one(url: str, group: list[Claim]) -> tuple[int, int]:
        page = pages.get(url)
        if not page:
            return 0, 0
        listing = "\n".join(f"{i}. {(c.label + ': ') if c.label else ''}{c.text}" for i, c in enumerate(group))
        async with sem:
            try:
                out = await judge.ainvoke(JUDGE.format(url=url, page=page[:PAGE_CHARS], claims=listing))
            except Exception:
                return 0, 0
        return len(group), apply_verdicts(group, [v.model_dump() for v in out.verdicts], page)

    results = await asyncio.gather(*(one(u, g) for u, g in sourced_by_page(guide).items()))
    judged, down = sum(r[0] for r in results), sum(r[1] for r in results)
    line(f"Semantic check: re-read {judged} sourced claim(s) against their pages, {down} not supported → uncertain")
    return judged, down
