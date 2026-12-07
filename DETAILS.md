# OAuth App Guides: full design notes

Before your AI agent's users can connect an app like HubSpot or Gmail, you often have to register an OAuth app with that provider, and sometimes get it approved. This project tells you, for any app, what that takes:

- **How hard it is**: easy, medium or hard.
- **How long it takes**: until it works for you, and until any customer can connect, including review waits.
- **What can block you**: install caps, reviews, security assessments, limits on unreviewed apps.
- **Who does what**: which steps you do yourself and which an agent can do.

Every claim in a guide is marked **tested** (seen during research), **sourced** (stated on the linked page) or **uncertain** (check before relying on it).

**Source:** https://github.com/sid1651/oauth-app-guides

## Key capabilities

| Capability | How it works | Where |
|---|---|---|
| Local mode with zero setup | Local storage in `./data` when `BUCKET` is unset; the 5 audited guides are seeded on first start, so the library works with **no keys at all** | `app/pipeline.py` (`put/get/seed_library`), `/files/...` |
| **Semantic evidence check** | A second, independent model call per cited page judges each claim supported / partial / unsupported and must quote the page verbatim; unsupported claims become uncertain, and quotes not present on the page are dropped | `agent.semantic_check`, `guide.apply_verdicts` |
| Per-claim freshness | Every claim is stamped `checked_at`; guides show their age (fresh / aging / stale) and a one-click **Regenerate** | `readiness.freshness`, `POST /guides/{slug}/regenerate` |
| **Path to production** & **launch blockers** | Four stages (app created → configured → provider verification → production-ready), each with who, how long, and what blocks it; launch blockers (security assessment, manual review, install cap, reduced limits, payment, developer account, verified domain), each backed by the guide's own claims | `app/readiness.py` |
| **Who does what** | Agent-doable work, steps behind your login (with direct console links), and human-only gates (review, assessment, payment) | `readiness.handoff` |
| **Interactive checklist** | Checkable steps and prerequisites saved in the browser | `guide.html` |
| **Configuration snippets** | `.env.example` per provider (download), redirect-URI and Composio auth-config snippets, from Composio's toolkit facts | `readiness.env_example`, `/guides/{slug}/env` |
| **Troubleshooting** | Common OAuth errors filled in with the provider's redirect URI and review-gated scopes (labelled as general OAuth 2.0 knowledge, not provider docs) | `readiness.troubleshooting` |
| **Managed vs. your own app** | Comparison between Composio-managed OAuth and registering your own app per provider | `readiness.comparison` |
| **Read-only portal explorer** | A local headless Chromium (Playwright) that only loads pages and reads them, never clicking, typing, or submitting (enforced in code); reports redirects to login walls, form fields, and links, and saves screenshots | `app/browser.py` |
| **Rate-limit resilience** | Backoff retries for 429/503 plus a model fallback chain; each guide records the models that actually answered | `agent.resilience`, `FALLBACK_MODELS` |

Everything in `app/readiness.py` is derived by code from the saved guide, so it works for every existing guide and keeps each claim's tested / sourced / uncertain tag. Its keyword rules are covered by `app/check.py` against the five real library guides (e.g. "Cost: Free" must not count as a payment blocker; Linear must have no blockers; a wait sentence with several durations shows "Varies" rather than a number picked out of it).

## Try it in a minute

1. **Open a guide from the library:**
   - Linear (easy);
   - Slack, HubSpot or Pipedrive (medium);
   - Gmail (hard).

   The summary on the right answers how hard it is and how long it takes. The numbered steps show exactly what to do.
2. **Research a new app.** Type a name or website into the search box, or click one of the "Try" suggestions. You'll watch three agents work in parallel, live screenshots included, and get a shareable guide in 3–5 minutes. This works for apps Composio doesn't cover too, such as Strava.

## How it works

```mermaid
flowchart TD
    U["Developer enters an app name or website"] --> W["Web app on Cloud Run<br/>streams live progress to the browser"]
    W --> C["Plain checks in code<br/>Composio toolkit facts, website, sign-in URL"]
    C --> team
    subgraph team ["Research team: Deep Agents + Gemini"]
        L["Lead writer"] --> S1["Setup researcher<br/>setup docs"]
        L --> S2["Approval researcher<br/>review rules, waits, caps"]
        L --> S3["Portal explorer<br/>real browser, screenshots"]
    end
    team -->|"search, read pages, browse"| T["Composio tools"]
    team --> E["Evidence check in code"]
    E --> B[("Cloud Storage<br/>guide, screenshots, icon")]
    B --> G["Shareable guide page<br/>with Markdown version and public trace"]
```

1. **Find the app in Composio.** Code looks the app up in Composio's API. That says whether Composio already provides an OAuth app, and gives the exact redirect URL and default scopes. The model never guesses those.
2. **Run plain checks.** Code confirms the website loads and calls the provider's sign-in URL with a made-up app ID, to see whether it rejects unknown apps. These are the "tested" facts that need no AI.
3. **Research in parallel.** A lead writer briefs three specialists at once:
   - one reads the setup docs;
   - one reads the review rules, waits, costs and install caps;
   - one opens the developer pages in a real browser and takes screenshots.

   They research through Composio's search, page-reading and browser tools, using Gemini (`gemini-3.8-flash`).
4. **Check the evidence.** The lead writer turns the findings into a guide, then code checks it:
   - a claim stays "sourced" only if its page was actually read during this run, and any number in it appears on that page;
   - steps are never "tested", because the agents never log in;
   - dead links make their claims "uncertain".
5. **Save and share.** The guide goes to local storage (`./data`) or Cloud Storage with its own link, a Markdown version, `.env.example`, and a public trace of every search and page behind it.

## Key decisions

- **Measure the whole path, to "any customer can connect".** Creating the app is the easy part. The surprises come later: Gmail's security assessment, HubSpot's 25-install cap, Slack's limits on apps outside its Marketplace. Every guide must state the install cap and any reduced limits before review.
- **Composio's facts are ground truth.** Each guide opens with "Do you need your own app?", answered from Composio's API, and ends with the hand-off to a Composio auth config.
- **Agents stay on public pages.** They read, search and browse, but never sign up, log in or submit forms. That's the honest line between what an agent can try and where you take over.
- **Code enforces honesty, not prompts.** Each evidence rule exists because an audit caught the model making that mistake (see [VERIFICATION.md](VERIFICATION.md)).
- **Fix the pipeline, never the guide.** When the audit found an error, we changed a prompt or a rule and regenerated. Guides are never hand-edited.
- **Keep it small.** One Cloud Run instance, one live run at a time, and up to 30 new guides a day, at roughly $0.12–0.16 of Gemini usage each.

## How we know the guides are right

We checked every sourced claim in the five library guides against the page it cites: **143 claims, 62% confirmed, 31% partly supported, 8% not on the cited page, 0 wrong.**

An earlier round of checks found real errors, each fixed in the pipeline:
- Slack's 2025 rate limits for apps outside its Marketplace were missing;
- HubSpot's 25-install cap was missed in one run;
- the "your own app gets your own rate limits" reason was wrong for Linear and Pipedrive;
- Gmail's sign-in check was misread.

Library guides carry an "Audited" badge. Guides generated by visitors say they haven't been checked by a person yet. Details are in [VERIFICATION.md](VERIFICATION.md).

## Limitations

- **The semantic check is a model judging a model.** It catches claims the cited page doesn't support and shows the quote it relied on, but it can be wrong; a verbatim-quote requirement keeps "supported" honest, and the five audited library guides predate it (their pages say so until regenerated).
- **A free Gemini key gives about one guide a day, at lower quality.** The free tier allows 20 requests per model per day and a guide needs ~40, so most calls fall through to weaker fallback models (in the first live GitHub test, the final guide kept only 2 steps of the 7 findings). With billing enabled (~$0.15 a guide) runs stay on `gemini-3.8-flash`.
- **Readiness stages and blockers are keyword rules over the guide's claims.** They're tested on the five library guides, but a new provider can phrase things the rules miss; every blocker shows the claims it came from so you can judge.

- **Nothing behind a login is tested.** No app was submitted for review, so wait times are the providers' own estimates.
- **"Sourced" means the page was read and cited.** Code checks numbers, scopes and rate-limit claims against the page, but not the meaning of every sentence.
- **An agent can miss a fact in one run and find it in the next.** The required install-cap and limits answers cover the facts that matter most.
- **One instance keeps live runs in memory.** A redeploy during a run loses that run; saved guides are unaffected.
- **A focused library, not 100.** Scaling means running the command-line tool over Composio's OAuth toolkits, at about 4 minutes and $0.15 each.

## Run it yourself

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.13+ for you). No Google Cloud account is needed locally.

```bash
uv sync --extra browser
cp .env.example .env                         # then fill in the keys below
uv run python -m app.check                   # self-check of the evidence and readiness rules (no keys needed)
uv run uvicorn app.main:app --port 8080      # the web app, at http://localhost:8080
uv run playwright install chromium           # once: the headless browser the portal explorer uses
uv run python -m app.pipeline "GitHub"       # research one app from the command line (needs keys)
```

| Variable | Needed for | Where to get it |
|---|---|---|
| `GEMINI_API_KEY` | live research + semantic check | https://aistudio.google.com/apikey (free tier) |
| `COMPOSIO_API_KEY` | toolkit facts, web search, page reading | https://platform.composio.dev → Settings → API keys |
| `BUCKET` | optional: Cloud Storage instead of `./data` | Google Cloud console; then `gcloud auth application-default login` |
| `LANGSMITH_API_KEY` | optional: public research-trace links | https://smith.langchain.com |

Without the first two keys the library, guide pages, Markdown and `.env` downloads all work; the "Research this app" box explains what's missing.

To deploy to Cloud Run (or any Docker host with the included `Dockerfile`, which bundles Playwright Chromium and the seeded library), keep the keys in Secret Manager. Set `BUCKET` only if you want guides persisted across container restarts (the bucket needs public read access for screenshots and icons); otherwise leave it unset to use local `./data`.

```bash
gcloud run deploy oauth-guides --source . --region us-central1 --allow-unauthenticated \
  --timeout 900 --max-instances 1 --no-cpu-throttling --memory 2Gi --service-account <sa> \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest,COMPOSIO_API_KEY=composio-api-key:latest,LANGSMITH_API_KEY=langsmith-api-key:latest \
  --set-env-vars BUCKET=<bucket>,LANGSMITH_TRACING=true,LANGSMITH_PROJECT=oauth-guides,DAILY_CAP=30
```

## What's where

| Path | What it does |
|---|---|
| `app/main.py` | Web pages, live progress, limits |
| `app/pipeline.py` | One guide run: plain checks, research, evidence check, save |
| `app/agent.py` | The four agents, their prompts, fallback chain, and semantic check |
| `app/browser.py` | Read-only headless Chromium portal explorer (Playwright) |
| `app/guide.py` | The guide's data model, the evidence rules, and the plain checks |
| `app/readiness.py` | Path to production, blockers, handoff, `.env.example`, troubleshooting |
| `app/check.py` | Self-check for evidence rules, readiness, and HTTP routes |
| `app/templates/` | The pages, plus the Markdown version of a guide |
| `verification/` | The audited guides and scripts that re-run the checks |
| `VERIFICATION.md` | How each guide was checked, and what was found and fixed |
