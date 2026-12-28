# Cerebro SEO Audit

A small, read-only Python CLI for reviewing multilingual static-site SEO. It highlights canonical and hreflang issues, missing and duplicate metadata, and (optionally) internal links whose destinations were not audited. It does not need API keys or an account.

Developed for [Cerebro Híbrido](https://cerebrohibrido.com). This project is independent of the production website and ships only synthetic examples. [Leer en español](README.es.md).

## Quick start

Python 3.10 or later. There are no runtime dependencies outside the Python standard library.

From the extracted project folder:

```sh
python3 -m cerebro_seo_audit --directory tests/fixtures/site \
  --base-url https://example.test/ --expected-lang es --expected-lang en \
  --expected-lang pt-BR --check-links --json
```

Expected result: three pages audited, zero findings. This is an entirely offline fixture and does not contact example.test.

To install locally in a virtual environment (the build step requires setuptools):

```sh
python3 -m venv .venv
# macOS or Linux:
. .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install .
cerebro-seo-audit --help
```

## Audit your website

Prefer offline checking of a generated directory before publishing:

```sh
cerebro-seo-audit --directory ./dist --base-url https://your-site.example/ \
  --max-pages 500 --json > seo-report.json
```

Only use live mode for a public website you own or have explicit permission to audit. The `--authorized` flag confirms that permission. Supply the final canonical HTTPS sitemap URL, not a redirect:

```sh
cerebro-seo-audit --sitemap https://your-site.example/sitemap.xml \
  --authorized --max-pages 50 --delay 1.5 --json > seo-live.json
```

The site above is a placeholder. Never audit someone else's site without authorization. Sitemap mode uses read-only GET requests, no login, cookies, API keys, POST requests, indexing submissions, or automatic changes. It checks robots.txt before crawling, honors disallow rules and supported crawl delays, stops on robots errors other than 404/410, rejects redirects and URLs outside the specified origin, refuses non-public DNS addresses, ignores query-bearing sitemap URLs, and fetches sequentially with at least 0.5 seconds between requests (default one second). It caps each response at 2 MiB, the number of sitemaps at 20, and HTML pages at 100 by default (1,000 maximum). It never follows internal links to fetch additional pages.

## Checks

- Canonical: missing, multiple, invalid, non-self references, unobserved or observed noindex targets.
- Hreflang: invalid syntax, duplicates, missing self, missing return links, inconsistent clusters, observed target-language mismatch and noindex; compares HTML with declared XHTML sitemap alternatives.
- Optional expected locales: repeat `--expected-lang es --expected-lang en --expected-lang pt-BR`. Use only for sites where those translations are expected on every indexable page.
- Metadata: missing titles/descriptions, duplicates among potentially indexable pages, and rough length hints (>70/>160 characters). Noindex and known non-self canonical pages are excluded from duplicate groups.
- Optional same-origin internal links: unobserved destinations are informational, **not proof of broken links**. External links are never requested. Links to assets, redirects or excluded pages can also be unobserved.
- Coverage: explicit partial status if page limits, excluded scope, non-HTML pages, robots restrictions or fetch failures prevent full observation.

## JSON interface, version 1

```json
{
  "schema_version": 1,
  "tool": "cerebro-seo-audit",
  "tool_version": "0.1.0",
  "mode": "directory",
  "target": "https://example.test/",
  "summary": {
    "discovered": 3,
    "audited": 3,
    "coverage_complete": true,
    "errors": 0,
    "warnings": 0,
    "info": 0
  },
  "findings": []
}
```

Every finding has `severity` (`error`, `warning`, `info`), stable machine-readable `code`, `url`, `detail`, and optional `target`. Results are sorted and omit timestamps. Query values and credentials in URLs are not printed in finding fields. Exception descriptions from the network stack may still contain diagnostic details, so review reports before sharing. Exit code 0 means no errors (warnings or partial coverage may still exist); 1 means one or more errors, including no auditable pages; 2 means invalid CLI options. Inspect `coverage_complete` before drawing site-wide conclusions.

## Limitations

- HTML head markup only; does not execute JavaScript, CSS, HTTP link headers, or render pages. UTF-8 is used for local HTML. Server response character sets are used when provided.
- Local URL mapping assumes `index.html` means a trailing slash and other HTML filenames retain their extension. Provide the correct public base, including any deployment subdirectory. No routing/rewrite emulation.
- Heuristics are not search-engine rules or ranking guarantees. A non-self canonical, incomplete alternate set, intentional locale exclusion or long title may be appropriate. Validate with your actual routing and Search Console.
- Same-origin only. Cross-domain hreflang can be legitimate; it is reported as unobserved, not fetched. Hreflang validation checks a practical syntax subset, not a complete language registry.
- XML sitemap indexes and URL sets are supported; compressed sitemap files and rich content-specific validation are not. Sitemap-only alternate declarations are flagged when HTML differs; using only one hreflang channel can be valid, so review this warning.
- Remote checks are best effort. DNS checks reduce accidental requests to non-public addresses; they are not a security boundary against DNS rebinding or untrusted network environments. Do not expose the CLI as a server accepting arbitrary URLs. The CLI does not request credentials, but audit reports can still contain site paths or diagnostics. Keep reports private unless reviewed.
- No search volume, ranking, analytics, accessibility certification, index submission or Search Console integration. The CLI is a diagnostic tool, not a substitute for checking live indexing.

## Tests

```sh
python3 -B -m unittest discover -s tests -v
```

Tests use synthetic HTML and a fake network fetcher. No live public crawl is needed.

## Optional agent skill

The reusable skill is included at `skills/cerebro-seo-audit/SKILL.md`. Copy that folder into your agent's skills directory and keep this CLI available on PATH in the environment where the skill will run (or point the agent to the extracted project). It guides a safe offline-first review and explains how to report findings without overstating coverage.

## License

MIT © 2026 Daniel Constante (Cerebro Híbrido).

## Related open-source tools

- [Cerebro Subtitle QA](https://github.com/danielconstante8-cyber/cerebro-subtitle-qa) — Check SRT/WebVTT timing and structure without editing captions.
- [Cerebro Video Preflight](https://github.com/danielconstante8-cyber/cerebro-video-preflight) — Check local media framing, codec, audio and optional full video decoding.
- [Cerebro PDF Check](https://github.com/danielconstante8-cyber/cerebro-pdf-check) — Inspect PDF extractability and possible scans locally; no OCR.

More resources for creators: [Cerebro Híbrido](https://cerebrohibrido.com/recursos/creadores/).
