# OAuth App Guides

**Live demo:** https://oauth-app-guides.onrender.com (free plan: the first visit after 15 idle minutes takes about a minute to wake up) · **Source:** https://github.com/sid1651/oauth-app-guides

Before your AI agent's users can connect Gmail, Slack or HubSpot, you may need your own OAuth app with that provider, and sometimes its approval. This app tells you, for any provider, what that takes:

- **How hard:** easy, medium or hard, with the reason.
- **How long:** until it works for you, and until *any customer* can connect, including review waits.
- **What blocks launch:** security assessments, install caps, manual review, reduced limits, fees.
- **Who does what:** what an agent can do, what needs your login, and human-only gates.
- **Exact steps:** numbered, with values to paste (the redirect URI comes from Composio's API) and a checklist.

Every claim is tagged **tested** (seen by our code), **sourced** (on the linked page, which the agents read) or **uncertain**.

Type any app name and three agents research it live in 3 to 5 minutes: a setup researcher, an approval researcher and a portal explorer that opens the developer pages in a real browser. Code then checks their evidence before the guide is saved.

## Try it

1. Open the [live demo](https://oauth-app-guides.onrender.com). The chart compares how long each provider takes to reach any customer.
2. Open **Gmail** (hard: security assessment, 4 to 8 weeks), then **Linear** (easy: same day, no blockers).
3. On a guide, tick a few steps, expand **Details**, and look at **Sources and gaps** to see what couldn't be verified.

4. Type any app name (try `Dropbox` or `zoom.us`) and watch three agents research it live; the guide opens when they finish, usually in under a minute.

The hosted demo runs on Render's free plan (512 MB), so its portal explorer reads pages over plain HTTP instead of a headless Chrome: login walls, form fields and links still show, screenshots don't. Run the full image locally or on a 1 GB+ host for screenshots.

## Run it yourself

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.13 for you).

```bash
uv sync --extra browser                  # dependencies, plus the headless browser package
uv run playwright install chromium       # once: the browser the portal explorer uses
cp .env.example .env                     # add GEMINI_API_KEY and COMPOSIO_API_KEY for live research
uv run python -m app.check               # self-check of the evidence and readiness rules (no keys needed)
uv run uvicorn app.main:app --port 8080  # http://localhost:8080
```

Without keys the library, guide pages, Markdown and `.env` downloads still work. Keys: [Gemini](https://aistudio.google.com/apikey), [Composio](https://platform.composio.dev) (Settings → API keys).

**Deploy:** the included `render.yaml` creates the free Render service (Blueprint → this repo → paste the two keys). `Dockerfile.light` (~200 MB at peak, no Chromium) fits 512 MB hosts; `Dockerfile` adds the headless browser and screenshots and needs about 1 GB. `vercel deploy --prod` serves the library only, since Vercel functions can't hold a 3 to 5 minute run.

## Key decisions

- **Measure the whole path to "any customer can connect",** not just "I have a client ID". The surprises come after setup: Gmail's paid security assessment, HubSpot's 25-install cap, Slack's throttling outside its Marketplace.
- **Composio's facts are ground truth.** Whether a managed app exists, the redirect URI and the default scopes come from Composio's API, never from the model.
- **Code enforces honesty, not prompts.** A claim stays "sourced" only if its page was read during the run and its numbers appear there. A second model must quote the page word for word, and dead links downgrade claims to uncertain.
- **Agents stay on public pages.** They read, search and browse, but never sign up, log in or submit forms. That is the honest line between what an agent can try and where you take over.
- **Fix the pipeline, never the guide.** Each evidence rule exists because an audit caught a real mistake. Guides are regenerated, not hand-edited.
- **A few deeply checked guides over many shallow ones.** Five guides were audited claim by claim (143 sourced claims: 62% confirmed, 31% partly, 8% not on the cited page, 0 wrong). See [VERIFICATION.md](VERIFICATION.md).

## Limitations

- **Nothing behind a login is tested.** No app was submitted for review, so wait times are the providers' own estimates.
- **The hosted demo trades screenshots for memory.** Render's free 512 MB can't hold Chromium (it peaks near 1 GB), so the portal explorer reads raw HTML there. It also sleeps after 15 idle minutes.
- **Gemini blocks some regions.** From Render's Singapore region every request failed with "User location is not supported"; the service runs in Oregon. The app logs a model check at startup so this shows up immediately.
- **Quality depends on the Gemini key.** A free key allows about one guide a day and falls back to lighter models, so most claims end up uncertain. A billed key costs about $0.15 a guide.
- **Blockers come from keyword rules** over the guide's claims. Every blocker shows the claims behind it, so you can judge.
- **The semantic check is a model judging a model.** The verbatim-quote rule keeps "supported" honest, but it can still be wrong. The five audited guides predate it.
- **One live run at a time, kept in memory.** A restart during a run loses that run; saved guides are safe.

## What's where

| Path | What it does |
|---|---|
| `app/main.py` | Web routes, live progress (SSE), limits |
| `app/pipeline.py` | One research run: plain checks, agents, evidence check, save |
| `app/agent.py` | The four agents, prompts, model fallbacks, semantic check |
| `app/guide.py` | Guide data model and evidence rules |
| `app/readiness.py` | Stages, blockers, who does what, config snippets |
| `app/browser.py` | Read-only headless browser for the portal explorer |
| `app/templates/` | The pages |
| `verification/`, `VERIFICATION.md` | Audited guides and how they were checked |
| `DETAILS.md` | Full design notes and architecture |
