"""A real, local headless browser for the portal explorer (replaces Composio's BROWSER_TOOL, retired in late 2026).

Safety is enforced in code, not in the prompt: this module only loads a URL and reads what is on screen. It never clicks,
types, fills or submits anything, so it cannot sign up or log in."""
import importlib.util
import os
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin

import httpx

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36 oauth-guide-bot"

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


def light_mode() -> bool:
    """BROWSER_MODE=light, or no playwright installed: read pages over plain HTTP instead of Chromium. Chromium and its
    driver peak near 1 GB, so small hosts (Render's free 512 MB) can only run live research this way."""
    if os.environ.get("BROWSER_MODE", "").lower() == "light":
        return True
    return importlib.util.find_spec("playwright") is None


class _Page(HTMLParser):
    """Title, visible-ish text, form inputs and links of an HTML page, without running its JavaScript."""
    SKIP = {"script", "style", "noscript", "template", "svg", "head"}

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.text, self.fields, self.links = base, "", [], [], []
        self._skip, self._in_title, self._link = 0, False, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("input", "select", "textarea"):
            kind = (a.get("type") or tag).lower()
            if kind not in ("hidden", "submit", "button", "image", "reset"):
                label = a.get("aria-label") or a.get("placeholder") or a.get("name") or a.get("id") or ""
                self.fields.append(f"{label.strip()[:60]} ({kind})")
        elif tag == "a" and a.get("href"):
            self._link = {"text": a.get("aria-label") or "", "url": urljoin(self.base, a["href"])}

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "a" and self._link:
            self._link["text"] = re.sub(r"\s+", " ", self._link["text"]).strip()[:80]
            if self._link["text"] and self._link["url"].startswith("http"):
                self.links.append(self._link)
            self._link = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip and data.strip():
            self.text.append(data.strip())
            if self._link is not None:
                self._link["text"] += " " + data


async def view_light(url: str, timeout_ms: int = 30000) -> PageView:
    """The same report as view(), from the page's HTML: redirects (so login walls still show), title, text, form
    fields and links. No screenshot, and nothing that only appears after JavaScript runs. Read-only: one GET."""
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_ms / 1000, headers={"User-Agent": UA}) as client:
        r = await client.get(url)
    p = _Page(str(r.url))
    if "html" in r.headers.get("content-type", "html"):
        p.feed(r.text[:2_000_000])
    seen, links = set(), []
    for l in p.links:
        if LINK_WORDS.search(l["text"] + " " + l["url"]) and l["url"] not in seen:
            seen.add(l["url"])
            links.append(l)
    return PageView(requested=url, final_url=str(r.url), status=r.status_code, title=re.sub(r"\s+", " ", p.title).strip(),
                    text="\n".join(p.text), fields=p.fields[:20], links=links)


async def view(url: str, timeout_ms: int = 30000) -> PageView:
    """Load one public page in headless Chromium and report what a visitor sees. Read-only."""
    if light_mode():
        return await view_light(url, timeout_ms)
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
