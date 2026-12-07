# Submission: OAuth App Guides

## 1. The problem, as I understand it

An agent product that acts in Gmail, Slack or HubSpot on a user's behalf needs that user to *connect* their account through OAuth. The consent screen belongs to an **OAuth app** registered with the provider:

- **Composio-managed app:** Composio has registered one. Users can connect today, under Composio's name and with Composio's default scopes.
- **Your own app:** your brand on the consent screen, any scopes you need, and your own relationship with the provider. Also the provider's review rules.

Registering the app is quick. The surprises come **after** it works for you:

- Gmail's restricted scopes need a paid third-party security assessment, taking weeks.
- HubSpot caps an unreviewed app at 25 installs.
- Slack throttles apps that aren't in its Marketplace.

Developers can't tell up front whether they face an hour or two months, or what will block them. Their only fallback is emailing the provider.

**So the guide has to measure the whole path, to "any customer can connect"**, not just "I have a client ID". That decision drives everything below.

## 2. Scope I chose, and why

| Chose | Instead of | Why |
|---|---|---|
| A handful of varied, deeply checked guides plus live generation | 100 shallow guides | The assignment says a focused slice is enough. Trust depends on evidence quality, and the pipeline is what scales (CLI: about 4 min and $0.15 per guide) |
| Every claim tagged **tested / sourced / uncertain**, enforced by code | Prose written by a model | A developer planning a launch needs to know what to double-check |
| Readiness derived from the guide: four stages, blockers, who does what | Free-text "difficulty" | These answer "what do I do next" and "what stops me launching" directly |
| Agents stay on public pages and never log in | Agents signing up for developer accounts | That's the honest line between what an agent can try and where you take over, and it keeps credentials out of the system |

## 3. Every requirement, and where it's met

| The assignment asks | Where | Status |
|---|---|---|
| Look up an app and get a guide you can use and share | Home page library → `/guides/<app>`; Copy link, Markdown version (`/guides/<app>.md`), `.env.example` download | ✅ |
| Submit a name or website and an agent investigates live, including apps outside the library | "Research this app" box → `/live/<app>` streams 3 parallel agents, then the guide. Works for apps Composio doesn't cover | ✅ (see §6 on API quota) |
| **How easy or difficult** | Difficulty rating with reasons, on each guide and in the library list | ✅ |
| **Likely time and effort, including any approval wait** | "Working for you" vs "Ready for any customer" times; Path to production stage 3 shows the provider's stated review wait | ✅ |
| **Requirements and nuances** | Before you start (prerequisites, browser observations), Permissions (scope review levels), Pitfalls, launch blockers | ✅ |
| **What an agent can do and where you take over** | "Who does what": agent-doable, behind your login (with console links), human-only gates; each step labelled "Agent can do this" or "You" | ✅ |
| Where to start, what to do next | Numbered steps with direct links and exact form values (the redirect URI is copied from Composio's API); interactive checklist with saved progress | ✅ |
| How to proceed when blocked | Troubleshooting (common OAuth errors with this provider's values), "When you're stuck" with support links and a ready-to-send email | ✅ |
| Use agents to investigate and attempt setup | Setup researcher, approval researcher and portal explorer (real headless browser, screenshots) run in parallel under a lead writer | ✅ investigate · ⚠️ attempt: public pages only, by design. See §5 |
| Be clear about what was tested, what sources support, what's uncertain | Coloured tag on every claim; evidence bar; semantic check with verbatim quotes; "Sources and gaps" panel; research age + Regenerate | ✅ |
| Demonstrate a few apps with different setup challenges | Linear (easy, no review) · Pipedrive / HubSpot / Slack (medium: review, install caps, throttling) · Gmail (hard: security assessment) · GitHub (easy) and Shopify (medium: Partner account, protected-data review), both generated live on 2026-12-06 | ✅ (GitHub and Shopify are thin on sources until regenerated with a billed key) |
| Check a sample against real sources or setup attempts; show what was learned, corrected, unverifiable | [VERIFICATION.md](VERIFICATION.md): 143-claim audit, the fixes it drove, and the 2026-12-06 live re-test (browser tool retired, quota, semantic check results) | ✅ |
| Link to the working experience | https://oauth-app-guides-ten.vercel.app (library; live research runs locally or from the Docker image, see §7) | ✅ |
| Source repository + README with setup, decisions, limitations | This repo; [README](README.md) | ✅ |
| Keep credentials out | `.env` is gitignored; `.env.example` has blanks only; the agents never handle provider credentials | ✅ |

## 4. Demo script (about 5 minutes)

1. **Library** (`/`): five providers sorted easy → hard. Note the "any customer" column: Same day for Linear, 4-8 weeks for Gmail.
2. **Gmail** (`/guides/gmail`), the hard case:
   - Path to production: stage 3 is required; production is gated by a security assessment, review and a 100-user cap.
   - Launch blockers: each one shows the sourced claim behind it.
   - Who does what: the security assessment is a human-only gate.
3. **Linear** (`/guides/linear`), the easy contrast: no blockers, review not needed, production the same day.
4. **Tick two steps**, reload: progress is kept. Open Configuration snippets, copy the `.env.example`, show the managed-vs-own comparison.
5. **Live**: type an app they choose. Three agents stream their searches, page reads, browser visits and screenshots, then the evidence check and the semantic check run, and the guide opens.
6. **Evidence**: open "Sources and gaps" and point at a claim marked "not on page". The system downgrades its own agents' work.

## 5. What was actually tested vs. sourced vs. uncertain

- **Tested (seen by our code or browser this run):**
  - Composio toolkit facts (managed app or not, redirect URI, default scopes);
  - the website loads;
  - the provider's authorize URL rejects a fake client ID;
  - browser observations of public developer pages, e.g. GitHub's create-app page redirects to a login wall asking for username and password.
- **Sourced:** stated on the page the agent read this run, with any numbers on that page, and judged by a second model reading the same page, which must quote it word for word.
- **Uncertain:** everything else, shown in amber and listed under "What we couldn't verify".
- **Not attempted:** actually registering an OAuth app or submitting one for review. That needs the developer's own login, and the agents never log in. No provider approval was completed; review waits are the providers' own published estimates.

## 6. Limitations to know before the live demo

- **Gemini free tier:** 20 requests per day per model, and a guide needs about 40. The fallback chain lets a free key finish about one guide a day, but on weaker models. **Live demos need a billed Gemini key** (~$0.15 a guide).
- **Readiness rules are keyword rules** over the guide's claims. They're tested on the 5 library guides; every blocker shows its source claims so a reader can judge.
- **Semantic check is a model judging a model.** The verbatim-quote rule keeps "supported" honest. The 5 library guides predate it and say so until regenerated.
- **One live run at a time**, kept in memory. A restart during a run loses that run; saved guides are safe.

## 7. Links

- **Working experience:** https://oauth-app-guides-ten.vercel.app
- **Source repository:** https://github.com/sid1651/oauth-app-guides
- **README** (setup, key decisions, limitations): [README.md](README.md)

The hosted demo on Vercel serves the full guide library, including guide pages, Markdown, `.env.example` downloads and the audit report. Vercel functions are short-lived, so live research (a 3 to 5 minute job with streamed progress and a headless browser) is switched off there with a notice. It runs locally (`uv run uvicorn app.main:app`) or from the included `Dockerfile` on any container host, with `GEMINI_API_KEY` and `COMPOSIO_API_KEY` set.
