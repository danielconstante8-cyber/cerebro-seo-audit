import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError

from cerebro_seo_audit.cli import (
    Report, audit, load_local, load_remote, normalize_url, parse_html,
    parse_sitemap, origin,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "site"
BASE = "https://example.test/"
XML = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
  <url><loc>https://example.test/</loc><xhtml:link rel="alternate" hreflang="en" href="https://example.test/en/"/></url>
  <url><loc>https://example.test/en/</loc></url>
  <url><loc>https://other.test/</loc></url>
  <url><loc>https://example.test/private/?token=secret</loc></url>
</urlset>"""
INDEX = """<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://example.test/child.xml</loc></sitemap></sitemapindex>"""


def html(path="/", title="Same", desc="Same description", extra="", page_lang="en", body=""):
    return f'<html lang="{page_lang}"><head><title>{title}</title><meta name="description" content="{desc}"><link rel="canonical" href="{BASE.rstrip("/")}{path}">{extra}</head><body>{body}</body></html>'


def codes(report):
    return {f["code"] for f in report.findings}


class FakeFetcher:
    def __init__(self):
        self.urls = []
    def load_robots(self, sitemap):
        self.urls.append("robots")
    def fetch(self, url):
        self.urls.append(url)
        if url.endswith("/sitemap.xml"):
            return INDEX.encode(), {}
        if url.endswith("/child.xml"):
            return XML.encode(), {}
        if url.endswith("/en/"):
            raise HTTPError(url, 404, "Not found", {}, io.BytesIO())
        return html().encode(), {"Content-Type": "text/html"}


class AuditTests(unittest.TestCase):
    def test_healthy_fixture(self):
        r = Report("directory", BASE)
        load_local(r, FIXTURE, BASE, 100)
        audit(r, check_links=True, expected_langs=("en", "es", "pt-br"))
        self.assertTrue(r.complete)
        self.assertEqual(len(r.pages), 3)
        self.assertEqual(r.findings, [])

    def test_duplicate_titles_and_metadata(self):
        r = Report("directory", BASE)
        r.pages = {BASE: parse_html(BASE, html()), BASE+"a/": parse_html(BASE+"a/", html("/a/"))}
        audit(r)
        self.assertIn("title.duplicate", codes(r))
        self.assertIn("description.duplicate", codes(r))

    def test_hreflang_reciprocity(self):
        r = Report("directory", BASE)
        r.pages = {
            BASE: parse_html(BASE, html(extra='<link rel="alternate" hreflang="en" href="/"><link rel="alternate" hreflang="es" href="/es/">')),
            BASE+"es/": parse_html(BASE+"es/", html("/es/", extra='<link rel="alternate" hreflang="es" href="/es/">', page_lang="es")),
        }
        audit(r)
        self.assertIn("hreflang.return_missing", codes(r))
        self.assertIn("hreflang.cluster_mismatch", codes(r))
        self.assertIn("hreflang.relative_url", codes(r))

    def test_invalid_canonical_and_duplicate_language(self):
        u = BASE+"en/"
        r = Report("directory", BASE)
        r.pages = {u: parse_html(u, html("/en/", extra='<link rel="canonical" href="/"><link rel="alternate" hreflang="en" href="/en/"><link rel="alternate" hreflang="en" href="/"><link rel="alternate" hreflang="??" href="/">'))}
        audit(r)
        self.assertTrue({"canonical.multiple", "hreflang.duplicate_language", "hreflang.invalid_language"} <= codes(r))

    def test_noindex(self):
        r = Report("sitemap", BASE)
        r.pages = {BASE: parse_html(BASE, html(), "noindex"), BASE+"a/": parse_html(BASE+"a/", html("/a/"))}
        audit(r)
        self.assertIn("sitemap.noindex", codes(r))
        self.assertNotIn("title.duplicate", codes(r))

    def test_unobserved_is_information(self):
        r = Report("directory", BASE)
        r.pages = {BASE: parse_html(BASE, html(extra='<link rel="alternate" hreflang="en" href="/"><link rel="alternate" hreflang="fr" href="/fr/">', body='<a href="/missing/">missing</a><a href="https://else.test/">external</a>'))}
        audit(r, check_links=True)
        self.assertIn("hreflang.target_unobserved", codes(r))
        self.assertIn("link.target_unobserved", codes(r))
        self.assertNotIn("hreflang.return_missing", codes(r))

    def test_normalize_url(self):
        self.assertEqual(normalize_url("HTTPS://EXAMPLE.TEST:443/en/#x"), BASE+"en/")
        self.assertIsNone(normalize_url("https://user:secret@example.test/"))
        self.assertIsNone(normalize_url("javascript:alert(1)"))
        self.assertIsNone(normalize_url("https://example.test:bad/"))

    def test_sitemap_index_scope_and_redaction(self):
        r = Report("sitemap", BASE+"sitemap.xml")
        f = FakeFetcher()
        alt = load_remote(r, r.target, 10, 1, 5, fetcher=f)
        audit(r, sitemap_alternates=alt)
        self.assertEqual(r.discovered, 2)
        self.assertEqual(len(r.pages), 1)
        self.assertFalse(r.complete)
        self.assertEqual(f.urls, ["robots", BASE+"sitemap.xml", BASE+"child.xml", BASE, BASE+"en/"])
        self.assertTrue({"scope.url_skipped", "page.http_error", "sitemap.hreflang_mismatch"} <= codes(r))
        self.assertNotIn("secret", json.dumps(r.result()))

    def test_xml_dtd_rejected(self):
        with self.assertRaises(ValueError):
            parse_sitemap(b'<!DOCTYPE x [<!ENTITY y "z">]><urlset/>')

    def test_limit_partial_coverage(self):
        r = Report("directory", BASE)
        load_local(r, FIXTURE, BASE, 1)
        self.assertFalse(r.complete)
        self.assertEqual(len(r.pages), 1)
        self.assertIn("coverage.limit", codes(r))

    def test_cli_entry_and_stable_json(self):
        cmd = [sys.executable, "-B", "-m", "cerebro_seo_audit", "--directory", str(FIXTURE), "--base-url", BASE, "--json"]
        first = subprocess.run(cmd, capture_output=True, text=True, check=True)
        second = subprocess.run(cmd, capture_output=True, text=True, check=True)
        self.assertEqual(first.stdout, second.stdout)
        r = json.loads(first.stdout)
        self.assertEqual(r["schema_version"], 1)
        self.assertEqual(r["summary"]["audited"], 3)

    def test_remote_requires_authorization(self):
        proc = subprocess.run([sys.executable, "-B", "-m", "cerebro_seo_audit", "--sitemap", BASE+"sitemap.xml"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("requires --authorized", proc.stderr)

    def test_no_pages_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, "-B", "-m", "cerebro_seo_audit", "--directory", tmp, "--base-url", BASE, "--json"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 1)
            self.assertEqual(json.loads(p.stdout)["summary"]["errors"], 1)


if __name__ == "__main__":
    unittest.main()
