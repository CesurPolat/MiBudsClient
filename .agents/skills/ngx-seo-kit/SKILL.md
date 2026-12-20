---
name: ngx-seo-kit
description: >
  Audit, validate, generate, and maintain Angular technical SEO, metadata,
  JSON-LD structured data, sitemaps, robots.txt, and GEO/AI search readiness
  using ngx-seo-kit MCP tools and CLI.
---

# ngx-seo-kit Agent Skill

Use this skill whenever working on SEO, metadata, JSON-LD, `sitemap.xml`, `robots.txt`, or build/live audits in an Angular project that uses `ngx-seo-kit`.

## Standard 4-Step Workflow

1. **Inspect First (Read-Only):**
   - Call `get_project_status` to check Angular version and SSR/prerender mode.
   - Call `run_seo_check` (`strict: true`) to validate `seo.config.ts`, metadata, and JSON-LD without writing files.
   - Call `run_seo_audit` with `dir` (e.g. `docs` or `dist/<app>/browser`) and/or `url` (live site) to get the `0-100` score, image pixel-vs-HTML report, AI crawler breakdown, and prioritized `P0`/`P1`/`P2` fixes.
   - Read MCP resources `ngx-seo-kit://config` and `ngx-seo-kit://rules` when you need the current config or scoring rules.

2. **Prioritize Honestly:**
   - Fix `P0` / `critical` blockers first (missing HTTPS redirect, `noindex` leaks, empty CSR shell, `robots.txt` blocking assets, broken JSON-LD).
   - Never penalize or fabricate urgency around 0-penalty myths (`/llms.txt`, artificial 150-word chunking, retired `FAQPage` rich results, sitemap `<priority>`/`<changefreq>`).
   - Keep AI search citability crawlers (`Googlebot`, `OAI-SearchBot`, `Claude-SearchBot`, `PerplexityBot`, `Applebot`) distinct from AI training crawlers (`GPTBot`, `Google-Extended`, `ClaudeBot`, `Applebot-Extended`).

3. **Approval Gate Before Risky Changes:**
   Ask for explicit user confirmation before modifying:
   - `robots.txt` allow/disallow rules,
   - `canonical` URLs or `noindex` directives,
   - permanent `301`/`308` redirects or URL slugs,
   - CDN / WAF / HTTP security headers.

4. **Apply & Prove:**
   - Import config/JSON-LD helpers from `ngx-seo-kit/config` inside `seo.config.ts` so Angular browser/SSR bundles never pull in Node-only CLI modules.
   - Wire runtime metadata via `provideNgxSeo(seoConfig)` from `ngx-seo-kit/angular`.
   - Use `generate_seo_files` (or `npx ngx-seo-kit generate`) and re-run `run_seo_check` (`strict: true`) + `run_seo_audit` to prove zero regressions.

## CLI Fallbacks (When MCP Is Not Connected)

```bash
npx ngx-seo-kit status
npx ngx-seo-kit check --strict --json
npx ngx-seo-kit audit --dir docs
npx ngx-seo-kit audit --url https://example.com --min-score 80
npx ngx-seo-kit generate
```
