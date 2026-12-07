# OAuth App Guides

**Live demo:** https://oauth-app-guides-ten.vercel.app · **Source:** https://github.com/sid1651/oauth-app-guides

Before your AI agent's users can connect Gmail, Slack or HubSpot, you may need your own OAuth app with that provider, and sometimes its approval. This app tells you, for any provider, what that takes:

- **How hard:** easy, medium or hard, with the reason.
- **How long:** until it works for you, and until *any customer* can connect, including review waits.
- **What blocks launch:** security assessments, install caps, manual review, reduced limits, fees.
- **Who does what:** what an agent can do, what needs your login, and human-only gates.
- **Exact steps:** numbered, with values to paste (the redirect URI comes from Composio's API) and a checklist.

Every claim is tagged **tested** (seen by our code), **sourced** (on the linked page, which the agents read) or **uncertain**.

Type any app name and three agents research it live in 3 to 5 minutes: a setup researcher, an approval researcher and a portal explorer that opens the developer pages in a real browser. Code then checks their evidence before the guide is saved.

## Try it

1. Open the [live demo](https://oauth-app-guides-ten.vercel.app). The chart compares how long each provider takes to reach any customer.
2. Open **Gmail** (hard: security assessment, 4 to 8 weeks), then **Linear** (easy: same day, no blockers).
3. On a guide, tick a few steps, expand **Details**, and look at **Sources and gaps** to see what couldn't be verified.

The hosted demo serves the guide library. Live research needs a long-running server, so run it locally or from the Docker image (below).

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

**Deploy:** `vercel deploy --prod` serves the library (live research is switched off there, with a notice). For live research, deploy the included `Dockerfile` to any container host with the two keys as secrets, such as Cloud Run, Render or Fly.

## Key decisions

- **Measure the whole path to "any customer can connect",** not just "I have a client ID". The surprises come after setup: Gmail's paid security assessment, HubSpot's 25-install cap, Slack's throttling outside its Marketplace.
- **Composio's facts are ground truth.** Whether a managed app exists, the redirect URI and the default scopes come from Composio's API, never from the model.
- **Code enforces honesty, not prompts.** A claim stays "sourced" only if its page was read during the run and its numbers appear there. A second model must quote the page word for word, and dead links downgrade claims to uncertain.
- **Agents stay on public pages.** They read, search and browse, but never sign up, log in or submit forms. That is the honest line between what an agent can try and where you take over.
- **Fix the pipeline, never the guide.** Each evidence rule exists because an audit caught a real mistake. Guides are regenerated, not hand-edited.
- **A few deeply checked guides over many shallow ones.** Five guides were audited claim by claim (143 sourced claims: 62% confirmed, 31% partly, 8% not on the cited page, 0 wrong). See [VERIFICATION.md](VERIFICATION.md).

## Limitations

- **Nothing behind a login is tested.** No app was submitted for review, so wait times are the providers' own estimates.
- **The hosted demo can't run live research.** Vercel functions are short-lived; a run needs a 3 to 5 minute job, streamed progress and a ~300 MB browser. Use local or Docker.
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
