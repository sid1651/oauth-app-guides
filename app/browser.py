"""A real, local headless browser for the portal explorer (replaces Composio's BROWSER_TOOL, retired in late 2026).

Safety is enforced in code, not in the prompt: this module only loads a URL and reads what is on screen. It never clicks,
types, fills or submits anything, so it cannot sign up or log in."""
import re
from dataclasses import dataclass, field

# links a developer starting out would follow
LINK_WORDS = re.compile(r"sign ?up|register|log ?in|sign ?in|developer|create|new app|oauth|api|console|partner|pricing|"
                        r"marketplace|app store|build|docs|get started", re.I)


@dataclass
class PageView:
    requested: str
    final_url: str
    status: int | None
    title: str
    text: str
    fields: list[str] = field(default_factory=list)   # visible form inputs, e.g. "email (email)", "password (password)"
    links: list[dict] = field(default_factory=list)   # [{"text", "url"}]
    screenshot: bytes = b""

    @property
    def login_wall(self) -> bool:
        """A password field, or a redirect to a sign-in/login URL."""
        return any("password" in f for f in self.fields) or bool(
            re.search(r"/(login|signin|sign_in|sign-in|auth|session)\b", self.final_url, re.I) and self.final_url != self.requested)

    def summary(self, text_chars: int = 3500) -> dict:
        return {"requested": self.requested, "final_url": self.final_url, "http_status": self.status,
                "redirected": self.final_url.rstrip("/") != self.requested.rstrip("/"), "title": self.title,
                "login_wall": self.login_wall, "form_fields": self.fields, "text": self.text[:text_chars],
                "links": self.links[:25], "visited": list(dict.fromkeys([self.requested, self.final_url]))}


FIELDS_JS = """() => [...document.querySelectorAll('input, select, textarea')]
  .filter(e => e.offsetParent !== null && !['hidden', 'submit', 'button'].includes(e.type))
  .map(e => {
    const label = (e.labels && e.labels[0] && e.labels[0].innerText) || e.getAttribute('aria-label') || e.placeholder || e.name || e.id || '';
    return `${label.trim().slice(0, 60)} (${e.type || e.tagName.toLowerCase()})`;
  }).slice(0, 20)"""

LINKS_JS = """() => [...document.querySelectorAll('a[href]')]
  .map(a => ({text: (a.innerText || a.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ').slice(0, 80), url: a.href}))
  .filter(l => l.text && l.url.startsWith('http'))"""


async def view(url: str, timeout_ms: int = 30000) -> PageView:
    """Load one public page in headless Chromium and report what a visitor sees. Read-only."""
    from playwright.async_api import async_playwright  # optional "browser" extra: the library-only Vercel build skips it
    async with async_playwright() as p:
        # container-friendly: Docker's /dev/shm is only 64 MB, and small hosts (512 MB) have no room for extra processes
        browser = await p.chromium.launch(headless=True, args=["--disable-dev-shm-usage", "--disable-gpu", "--no-zygote",
                                                               "--disable-extensions", "--renderer-process-limit=1"])
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 900},
                                          user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                                                     "(KHTML, like Gecko) Chrome/130.0 Safari/537.36 oauth-guide-bot")
            response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                await page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:
                pass  # busy pages never go idle; what has rendered is enough
            text = re.sub(r"\n{3,}", "\n\n", await page.inner_text("body"))
            links = [l for l in await page.evaluate(LINKS_JS) if LINK_WORDS.search(l["text"] + " " + l["url"])]
            seen, uniq = set(), []
            for l in links:
                if l["url"] not in seen:
                    seen.add(l["url"])
                    uniq.append(l)
            return PageView(requested=url, final_url=page.url, status=response.status if response else None,
                            title=await page.title(), text=text, fields=await page.evaluate(FIELDS_JS), links=uniq,
                            screenshot=await page.screenshot(type="png"))
        finally:
            await browser.close()
