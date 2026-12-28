"""Read-only audit of static HTML or an authorized, same-origin public sitemap."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from html.parser import HTMLParser
import ipaddress
import json
from pathlib import Path
import re
import socket
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit, urlunsplit, urldefrag
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

from . import __version__

MAX_BYTES = 2 * 1024 * 1024
MAX_SITEMAPS = 20
UA = "CerebroSEOAudit/0.1 (+https://cerebrohibrido.com)"
LANG = re.compile(r"^(?:[a-z]{2,3})(?:-[a-z0-9]{2,8})*$", re.I)
WS = re.compile(r"\s+")


def clean_text(s):
    return WS.sub(" ", s).strip()


def normalize_url(url):
    """Normalize scheme/host/default port and fragment, not path slash or query."""
    try:
        p = urlsplit(url)
        if p.scheme.lower() not in {"http", "https"} or not p.hostname:
            return None
        if p.username is not None or p.password is not None:
            return None
        if any(c.isspace() for c in url) or "\\" in url:
            return None
        scheme = p.scheme.lower()
        host = p.hostname.lower()
        if ":" in host:
            host = "[" + host + "]"
        port = p.port
        netloc = host + (f":{port}" if port is not None and (scheme, port) not in {("https", 443), ("http", 80)} else "")
        return urlunsplit((scheme, netloc, p.path or "/", p.query, ""))
    except (ValueError, UnicodeError):
        return None


def origin(url):
    u = normalize_url(url)
    if u is None:
        raise ValueError("Expected an absolute HTTP(S) URL without credentials")
    p = urlsplit(u)
    return p.scheme, p.netloc


def file_url(root, path, base):
    rel = path.relative_to(root).as_posix()
    if rel.lower() == "index.html":
        rel = ""
    elif rel.lower().endswith("/index.html"):
        rel = rel[:-len("index.html")]
    return normalize_url(urljoin(base, quote(rel, safe="/")))


@dataclass
class Page:
    url: str
    title: str = ""
    description: str = ""
    titles: int = 0
    descriptions: int = 0
    lang: str = ""
    canonicals: list[str] = field(default_factory=list)
    alternates: list[tuple[str, str]] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    noindex: bool = False
    base_href: str = ""


class HeadParser(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.page = Page(url)
        self.head = False
        self.in_title = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): v or "" for k, v in attrs}
        if tag == "html":
            self.page.lang = a.get("lang", "").strip()
        elif tag == "head":
            self.head = True
        elif tag == "body":
            self.head = False
        elif tag == "a" and a.get("href"):
            self.page.links.append(a["href"])
        if not self.head:
            return
        if tag == "title":
            self.in_title = True
            self.page.titles += 1
            self.parts = []
        elif tag == "base" and not self.page.base_href:
            self.page.base_href = a.get("href", "").strip()
        elif tag == "meta":
            name = a.get("name", "").strip().lower()
            if name == "description":
                self.page.descriptions += 1
                if self.page.descriptions == 1:
                    self.page.description = clean_text(a.get("content", ""))
            if name in {"robots", "googlebot", "bingbot"}:
                tokens = re.split(r"[,;\s]+", a.get("content", "").lower())
                if "noindex" in tokens or "none" in tokens:
                    self.page.noindex = True
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel:
                self.page.canonicals.append(a.get("href", "").strip())
            if "alternate" in rel and "hreflang" in a:
                self.page.alternates.append((a.get("hreflang", "").strip().lower(), a.get("href", "").strip()))

    def handle_endtag(self, tag):
        if tag == "title" and self.in_title:
            if self.page.titles == 1:
                self.page.title = clean_text("".join(self.parts))
            self.in_title = False
        elif tag == "head":
            self.head = False

    def handle_data(self, data):
        if self.in_title:
            self.parts.append(data)


def parse_html(url, raw, header_robots=""):
    parser = HeadParser(url)
    parser.feed(raw)
    parser.close()
    page = parser.page
    if re.search(r"\b(?:noindex|none)\b", header_robots, flags=re.I):
        page.noindex = True
    return page


def resolve(page, value):
    if not value:
        return None
    base = normalize_url(urljoin(page.url, page.base_href)) if page.base_href else page.url
    return normalize_url(urljoin(base or page.url, value))


class Report:
    def __init__(self, mode, target):
        self.mode, self.target = mode, target
        self.pages = {}
        self.findings = []
        self._keys = set()
        self.discovered = 0
        self.complete = True

    def add(self, severity, code, url, detail, target=None):
        def redact(value):
            try:
                p = urlsplit(value)
                if p.query or p.username is not None or p.password is not None:
                    clean_host = p.netloc.rsplit("@", 1)[-1]
                    return urlunsplit((p.scheme, clean_host, p.path, "[redacted]" if p.query else "", ""))
            except ValueError:
                return "[invalid URL]"
            return value
        item = {"severity": severity, "code": code, "url": redact(url), "detail": detail}
        if target is not None:
            item["target"] = redact(target)
        key = tuple(sorted(item.items()))
        if key not in self._keys:
            self._keys.add(key)
            self.findings.append(item)

    def result(self):
        counts = Counter(i["severity"] for i in self.findings)
        return {
            "schema_version": 1,
            "tool": "cerebro-seo-audit",
            "tool_version": __version__,
            "mode": self.mode,
            "target": self.target,
            "summary": {
                "discovered": self.discovered,
                "audited": len(self.pages),
                "coverage_complete": self.complete,
                "errors": counts["error"],
                "warnings": counts["warning"],
                "info": counts["info"],
            },
            "findings": sorted(self.findings, key=lambda x: (
                {"error": 0, "warning": 1, "info": 2}[x["severity"]],
                x["code"], x["url"], x.get("target", ""), x["detail"])),
        }


def alternate_map(report, page):
    out = {}
    for lang, href in page.alternates:
        if lang != "x-default" and not LANG.fullmatch(lang):
            report.add("error", "hreflang.invalid_language", page.url, "Invalid or unsupported hreflang syntax.", lang)
            continue
        target = resolve(page, href)
        if not target:
            report.add("error", "hreflang.invalid_url", page.url, "Alternate has an empty or invalid URL.", href)
            continue
        if not urlsplit(href).scheme:
            report.add("warning", "hreflang.relative_url", page.url, "Use an absolute alternate URL.", href)
        if lang in out:
            report.add("error", "hreflang.duplicate_language", page.url, "Multiple alternates declare the same language.", lang)
            continue
        out[lang] = target
    return out


def audit(report, *, check_links=False, expected_langs=(), sitemap_alternates=None):
    pages = report.pages
    maps = {url: alternate_map(report, page) for url, page in sorted(pages.items())}
    title_groups, desc_groups = defaultdict(list), defaultdict(list)
    known_orig = {origin(url) for url in pages}
    for url, page in sorted(pages.items()):
        if not page.lang:
            report.add("warning", "html.lang_missing", url, "HTML language is missing.")
        elif not LANG.fullmatch(page.lang):
            report.add("warning", "html.lang_invalid", url, "HTML language does not match supported BCP 47 pattern.", page.lang)
        if not page.title:
            report.add("error", "title.missing", url, "Title is missing or empty.")
        elif len(page.title) > 70:
            report.add("info", "title.long", url, "Title exceeds 70 characters (heuristic).")
        if page.titles > 1:
            report.add("warning", "title.multiple", url, "More than one title tag in head.")
        if not page.description:
            report.add("warning", "description.missing", url, "Meta description is missing or empty.")
        elif len(page.description) > 160:
            report.add("info", "description.long", url, "Meta description exceeds 160 characters (heuristic).")
        if page.descriptions > 1:
            report.add("warning", "description.multiple", url, "More than one meta description in head.")
        if not page.canonicals:
            report.add("warning", "canonical.missing", url, "No canonical declared in HTML head.")
        elif len(page.canonicals) > 1:
            report.add("error", "canonical.multiple", url, "Multiple canonical declarations.")
        else:
            canonical = resolve(page, page.canonicals[0])
            if not canonical:
                report.add("error", "canonical.invalid_url", url, "Canonical is empty or invalid.")
            elif canonical != url:
                report.add("warning", "canonical.nonself", url, "Canonical differs from audited URL; check whether intentional.", canonical)
                if canonical in pages and pages[canonical].noindex:
                    report.add("error", "canonical.points_to_noindex", url, "Canonical target observed with noindex.", canonical)
                elif canonical not in pages:
                    report.add("info", "canonical.target_unobserved", url, "Canonical target not audited; status is unknown.", canonical)
        if page.noindex and report.mode == "sitemap":
            report.add("warning", "sitemap.noindex", url, "Sitemap URL declares noindex.")
        unique_self = len(page.canonicals) == 1 and resolve(page, page.canonicals[0]) == url
        if not page.noindex and (unique_self or not page.canonicals):
            if page.title:
                title_groups[clean_text(page.title).casefold()].append(url)
            if page.description:
                desc_groups[clean_text(page.description).casefold()].append(url)
        alts = maps[url]
        if alts:
            lang = page.lang.lower()
            self_langs = {k for k, v in alts.items() if v == url and k != "x-default"}
            if not self_langs:
                report.add("error", "hreflang.self_missing", url, "Alternate cluster has no language-specific self entry.")
            if lang and self_langs and lang not in self_langs and not any(x.split("-")[0] == lang.split("-")[0] for x in self_langs):
                report.add("warning", "hreflang.html_lang_mismatch", url, "HTML language differs from language-specific self alternate.", page.lang)
            for alt_lang, target in sorted(alts.items()):
                if target == url:
                    continue
                if target not in pages:
                    report.add("info", "hreflang.target_unobserved", url, "Alternate not audited; reciprocity and status are unknown.", target)
                    continue
                other_page = pages[target]
                if other_page.noindex:
                    report.add("error", "hreflang.points_to_noindex", url, "Alternate target declares noindex.", target)
                if alt_lang != "x-default" and other_page.lang and alt_lang.split("-")[0] != other_page.lang.lower().split("-")[0]:
                    report.add("warning", "hreflang.target_lang_mismatch", url, "Target HTML language differs from declared alternate.", target)
                if self_langs and not any(maps[target].get(own) == url for own in self_langs):
                    report.add("error", "hreflang.return_missing", url, "Audited alternate does not link back in a source self-language.", target)
                if alts != maps[target]:
                    report.add("warning", "hreflang.cluster_mismatch", url, "Audited alternate has a different set of language mappings.", target)
            if expected_langs:
                missing = sorted(set(expected_langs) - alts.keys())
                if missing:
                    report.add("warning", "hreflang.expected_missing", url, "Configured expected languages missing: " + ", ".join(missing))
        elif expected_langs and not page.noindex:
            report.add("warning", "hreflang.expected_missing", url, "No alternate declarations; expected: " + ", ".join(expected_langs))
        if sitemap_alternates and url in sitemap_alternates:
            declared = sitemap_alternates[url]
            if declared and declared != alts:
                report.add("warning", "sitemap.hreflang_mismatch", url, "HTML and sitemap alternate mappings differ.")
        if check_links:
            for href in page.links:
                target = resolve(page, href)
                if not target or origin(target) not in known_orig:
                    continue
                if target not in pages and target != url:
                    report.add("info", "link.target_unobserved", url, "Internal-link target not audited; may be an asset, omitted URL, or error. Not a confirmed broken link.", target)
    for groups, code in [(title_groups, "title.duplicate"), (desc_groups, "description.duplicate")]:
        for urls in sorted(groups.values()):
            if len(urls) > 1:
                for url in urls:
                    report.add("warning", code, url, f"Shared by {len(urls)} audited, potentially indexable pages.", next(u for u in urls if u != url))


def load_local(report, directory, base, limit):
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Static directory is not a directory")
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in {".html", ".htm"})
    report.discovered = len(files)
    if len(files) > limit:
        report.complete = False
        report.add("info", "coverage.limit", base, f"Auditing only the first {limit} HTML files.")
    for f in files[:limit]:
        url = file_url(root, f, base)
        if not url:
            report.complete = False
            continue
        if f.is_symlink() or not f.resolve().is_relative_to(root):
            report.complete = False
            report.add("warning", "file.symlink_skipped", url, "Symbolic link or path outside root skipped.")
            continue
        if url in report.pages:
            report.add("error", "file.url_collision", url, "Multiple files map to the same URL.")
            continue
        try:
            if f.stat().st_size > MAX_BYTES:
                raise ValueError("file exceeds 2 MiB limit")
            with f.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("file exceeds 2 MiB limit")
            report.pages[url] = parse_html(url, raw.decode("utf-8-sig", errors="replace"))
        except (OSError, ValueError) as exc:
            report.complete = False
            report.add("error", "file.read_failed", url, str(exc))


def public_address(host):
    """Reject addresses that are not globally routable; a CLI, not an SSRF sandbox."""
    try:
        addresses = {r[4][0] for r in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    except OSError as exc:
        raise ValueError("DNS resolution failed") from exc
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise ValueError("Host resolves to a non-public address")


class SameOriginRedirect(HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 1

    def __init__(self, expected):
        self.expected = expected

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if normalize_url(newurl) is None or origin(newurl) != self.expected:
            raise ValueError("Redirect outside authorized origin")
        # Reject redirects rather than adding unpaced requests or ambiguous URL aliases.
        raise ValueError(f"Redirect ({code}); use the canonical sitemap URL directly")


class PublicFetcher:
    def __init__(self, sitemap, delay, timeout):
        self.expected = origin(sitemap)
        self.host = urlsplit(sitemap).hostname
        self.delay = delay
        self.timeout = timeout
        self.last = 0.0
        self.opener = build_opener(ProxyHandler({}), SameOriginRedirect(self.expected))
        self.robots = None

    def fetch(self, url, *, robots=True):
        if normalize_url(url) is None or origin(url) != self.expected:
            raise ValueError("URL outside the authorized origin")
        if robots and self.robots and not self.robots.can_fetch(UA, url):
            raise PermissionError("Disallowed by robots.txt")
        public_address(self.host)
        wait = self.delay - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.monotonic()
        req = Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}, method="GET")
        with self.opener.open(req, timeout=self.timeout) as response:
            if int(response.headers.get("Content-Length", "0")) > MAX_BYTES:
                raise ValueError("response exceeds 2 MiB limit")
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise ValueError("response exceeds 2 MiB limit")
            return body, response.headers

    def load_robots(self, sitemap):
        url = urljoin(sitemap, "/robots.txt")
        self.robots = RobotFileParser(url)
        try:
            data, _ = self.fetch(url, robots=False)
            self.robots.parse(data.decode("utf8", errors="replace").splitlines())
            delay = self.robots.crawl_delay(UA)
            if delay is not None:
                self.delay = max(self.delay, delay)
            rate = self.robots.request_rate(UA)
            if rate is not None and rate.requests > 0:
                self.delay = max(self.delay, rate.seconds / rate.requests)
        except HTTPError as exc:
            if exc.code in (404, 410):
                self.robots.parse([])
            else:
                raise ValueError(f"robots.txt returned HTTP {exc.code}; crawl stopped") from exc


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def parse_sitemap(data):
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)", data, flags=re.I):
        raise ValueError("XML declarations for external entities or DTDs are unsupported")
    root = ET.fromstring(data)
    kind = local_name(root.tag)
    if kind not in {"urlset", "sitemapindex"}:
        raise ValueError("Expected sitemap urlset or sitemapindex XML")
    rows = []
    for entry in root:
        if local_name(entry.tag) not in {"url", "sitemap"}:
            continue
        loc = next((clean_text(x.text or "") for x in entry if local_name(x.tag) == "loc"), "")
        if not loc:
            continue
        alts = {x.attrib.get("hreflang", "").lower(): x.attrib.get("href", "") for x in entry
                if x.tag == "{http://www.w3.org/1999/xhtml}link" and x.attrib.get("rel", "").lower() == "alternate"}
        rows.append((loc, alts))
    return kind, rows


def load_remote(report, sitemap, limit, delay, timeout, fetcher=None):
    fetcher = fetcher or PublicFetcher(sitemap, delay, timeout)
    allowed = origin(sitemap)
    fetcher.load_robots(sitemap)
    pending, visited, entries = [sitemap], set(), {}
    while pending:
        item = pending.pop(0)
        if item in visited:
            continue
        if len(visited) >= MAX_SITEMAPS:
            report.complete = False
            report.add("warning", "coverage.sitemap_limit", sitemap, f"Stopped at {MAX_SITEMAPS} sitemap files.")
            break
        visited.add(item)
        try:
            raw, _ = fetcher.fetch(item)
            kind, rows = parse_sitemap(raw)
        except (HTTPError, URLError, OSError, ValueError, ET.ParseError) as exc:
            report.complete = False
            report.add("error", "sitemap.fetch_failed", item, str(exc))
            continue
        for loc, alts in rows:
            url = normalize_url(loc)
            if not url or origin(url) != allowed or urlsplit(url).query:
                report.complete = False
                report.add("warning", "scope.url_skipped", item, "Invalid, query-bearing, or out-of-origin sitemap URL skipped.", loc)
                continue
            if kind == "sitemapindex":
                if url not in visited and url not in pending:
                    pending.append(url)
            else:
                if url in entries:
                    report.add("warning", "sitemap.duplicate_url", url, "Duplicate sitemap URL.")
                entries[url] = {k: normalize_url(v) for k, v in alts.items()}
    report.discovered = len(entries)
    if len(entries) > limit:
        report.complete = False
        report.add("info", "coverage.limit", sitemap, f"Auditing only the first {limit} sitemap URLs.")
    for url in sorted(entries)[:limit]:
        try:
            raw, headers = fetcher.fetch(url)
            ctype = headers.get("Content-Type", "")
            if ctype and "html" not in ctype.lower():
                report.add("info", "page.non_html", url, "Non-HTML response skipped.")
                report.complete = False
                continue
            enc = headers.get_content_charset() if hasattr(headers, "get_content_charset") else None
            report.pages[url] = parse_html(url, raw.decode(enc or "utf-8", errors="replace"), headers.get("X-Robots-Tag", ""))
        except PermissionError as exc:
            report.complete = False
            report.add("warning", "page.robots_blocked", url, str(exc))
        except HTTPError as exc:
            report.complete = False
            report.add("error", "page.http_error", url, f"HTTP {exc.code}")
        except (URLError, OSError, ValueError, LookupError) as exc:
            report.complete = False
            report.add("error", "page.fetch_failed", url, str(exc))
    return entries


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--directory", metavar="DIR", help="Audit a local static HTML tree (no network).")
    src.add_argument("--sitemap", metavar="URL", help="Audit sitemap of a same-origin, authorized public website.")
    parser.add_argument("--base-url", help="Public base URL for local HTML routing (must end in slash).")
    parser.add_argument("--authorized", action="store_true", help="Confirm authorization to audit the public origin.")
    parser.add_argument("--max-pages", type=int, default=100, help="Maximum HTML pages, default 100; range 1–1000.")
    parser.add_argument("--delay", type=float, default=1.0, help="Minimum seconds between network requests (>=0.5).")
    parser.add_argument("--timeout", type=float, default=10.0, help="Network request timeout in seconds (1–30).")
    parser.add_argument("--expected-lang", action="append", default=[], help="Expected language code; repeat per locale.")
    parser.add_argument("--check-links", action="store_true", help="Report unobserved same-origin HTML link targets without fetching them.")
    parser.add_argument("--json", action="store_true", help="Emit stable machine-readable JSON.")
    parser.add_argument("--version", action="version", version=__version__)
    args = parser.parse_args(argv)
    if not 1 <= args.max_pages <= 1000:
        parser.error("--max-pages must be between 1 and 1000")
    if not 0.5 <= args.delay <= 60 or not 1 <= args.timeout <= 30:
        parser.error("--delay must be 0.5–60 seconds; --timeout 1–30")
    langs = sorted(set(l.lower() for l in args.expected_lang))
    if any(not LANG.fullmatch(l) for l in langs):
        parser.error("--expected-lang expects a language tag such as en or pt-BR")
    if args.directory:
        base = normalize_url(args.base_url or "")
        if not base or urlsplit(base).query or not base.endswith("/"):
            parser.error("--directory requires an absolute --base-url ending in /")
        report = Report("directory", base)
    else:
        if not args.authorized:
            parser.error("--sitemap requires --authorized for a website you own or have permission to audit")
        sitemap = normalize_url(args.sitemap)
        if not sitemap or urlsplit(sitemap).scheme != "https" or urlsplit(sitemap).query:
            parser.error("--sitemap requires a public HTTPS URL without credentials or a query")
        report = Report("sitemap", sitemap)
    try:
        if args.directory:
            load_local(report, args.directory, base, args.max_pages)
            alts = None
        else:
            alts = load_remote(report, sitemap, args.max_pages, args.delay, args.timeout)
        audit(report, check_links=args.check_links, expected_langs=langs, sitemap_alternates=alts)
    except (ValueError, OSError, URLError) as exc:
        report.complete = False
        report.add("error", "audit.failed", report.target, str(exc))
    if not report.pages:
        report.complete = False
        report.add("error", "coverage.no_pages", report.target, "No HTML pages were audited.")
    result = report.result()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        s = result["summary"]
        print(f"Audited {s['audited']} / {s['discovered']} pages | {s['errors']} errors, {s['warnings']} warnings, {s['info']} info")
        print("Coverage:", "complete" if s["coverage_complete"] else "partial")
        for f in result["findings"]:
            print(f"{f['severity'].upper()} [{f['code']}] {f['url']}: {f['detail']}" + (f" ({f['target']})" if "target" in f else ""))
    return 1 if result["summary"]["errors"] else 0
