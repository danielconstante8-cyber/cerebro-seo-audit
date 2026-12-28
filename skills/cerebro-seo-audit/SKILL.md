---
name: cerebro-seo-audit
description: Audit static HTML or an explicitly authorized public sitemap for multilingual SEO using the Cerebro SEO Audit CLI; check canonical, hreflang reciprocity, duplicate metadata and optionally unobserved internal link targets. Use for pre-deployment international SEO QA, not for live ranking analysis or automatic website edits.
---

# Cerebro SEO Audit

Prefer an offline audit of a site's generated HTML directory. This skill requires the supplied CLI available on PATH as `cerebro-seo-audit`, or run `python3 -m cerebro_seo_audit` from the extracted project folder. Do not install arbitrary packages or request credentials.

1. Identify the generated directory and its actual public base URL. Avoid auditing unrelated directories.
2. Run the local command, with JSON output:

   ```sh
   cerebro-seo-audit --directory ./dist --base-url https://your-site.example/ --max-pages 500 --json
   ```

   If the request is explicitly about a live site owned or authorized by the user, use a final HTTPS sitemap URL and a bounded crawl:

   ```sh
   cerebro-seo-audit --sitemap https://your-site.example/sitemap.xml --authorized --max-pages 50 --delay 1.5 --json
   ```

   Replace placeholders with actual authorized inputs. Never use remote mode to audit a third-party site without permission. Do not retry to bypass robots restrictions or blocked requests.

3. If the site expects the same locales on every indexable page, add repeated flags such as `--expected-lang en --expected-lang es --expected-lang pt-BR`. Do not assume untranslated regional content is an error. Add `--check-links` only if useful; it does not fetch links.
4. Read `summary.coverage_complete`, audited/discovered counts and finding codes. Prioritize observed canonical conflicts, broken hreflang reciprocity and missing titles. Mark warnings as review candidates rather than asserting all are defects. Unobserved targets are not confirmed broken links. Metadata length is a heuristic, not a guaranteed SEO improvement.
5. Verify representative HTML yourself when a correction is important. Preserve intended content, canonical URLs, regional exclusions and licenses. Return a prioritized list of findings, URLs, proposed actions and limitations. Do not edit, deploy or submit indexing requests unless the user separately authorized those actions.
6. Treat the JSON report as potentially private; it may contain site paths or error details. Never publish it without review.

The project README describes mode limits and the JSON schema. The offline synthetic test fixture is under `tests/fixtures/site`.
