# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A single-file, stdlib-only Python 3 script (`fetch_unleashed.py`) that pulls the product catalogue from the Unleashed inventory API and writes a fixed 5-column CSV. The CSV is meant to be uploaded to Claude for a downstream "attribute-set audit" — so the script's real job is to reliably surface each product's **Attribute Set** field, whose exact name varies between Unleashed accounts.

No dependencies, no build, no tests, no lint config. It runs anywhere Python 3 is installed.

## Commands

```bash
# Smoke test first — one page only, confirms auth + that the Attribute Set field is present
python3 fetch_unleashed.py --out sample.csv --max-pages 1

# Full catalogue
python3 fetch_unleashed.py --out unleashed_products.csv

# Flags: --page-size (default 200), --max-pages (0 = all pages)
```

Credentials come from env vars `UNLEASHED_API_ID` / `UNLEASHED_API_KEY`, or are prompted interactively (the key is read with `getpass`, hidden). Get them in Unleashed under **Integration > API Access**.

## Architecture / things that will bite you

- **Unleashed auth is HMAC-SHA256 over the query string ONLY** (not the full URL, not the path). `sign()` HMACs the exact `pageSize=...` query string using the API *key* as the secret, base64-encodes it, and sends it as the `api-auth-signature` header; the API *ID* goes in `api-auth-id`. If you change how the URL query is built in `get_page()`, the signed string and the actual query must stay byte-identical or every request 403s.
- **Pagination puts the page number in the path**, not the query: `GET /Products/{page}?pageSize=N`. Page 1's response `Pagination.NumberOfPages` drives the loop; there's a 0.3s sleep between pages to stay polite to the API.
- **Attribute Set detection is deliberately fuzzy.** `ATTR_KEYS` lists candidate field names because accounts expose this field under different keys. `attr_set_of()` returns `(value, present)`; `name_of()` unwraps dict-valued fields (tries `Name`, `GroupName`, `AttributeSetName`, `Title`). On page 1, if no candidate key is found, the script prints the product's top-level field names to stderr so the schema can be adapted — extend `ATTR_KEYS` / `name_of` rather than hardcoding.
- **Output is Excel-friendly:** written with `utf-8-sig` (BOM). Fixed columns: `Product Code`, `Product Description`, `Product Group`, `Product Sub Group`, `Attribute Set`. Product code/description each fall back to alternate API keys (`Code` / `Description`).
- **Read-only and side-effect-free:** the script only issues `GET /Products` and writes the one CSV — nothing else is persisted or transmitted. Keep it that way.
- **Progress and warnings go to stderr; only the CSV is data.** If `attr_seen == 0` the script warns loudly that the audit shouldn't be run on that output.
