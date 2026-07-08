#!/usr/bin/env python3
"""
Searay - pull products from the Unleashed API into a CSV the attribute-set
audit reads. Run this on YOUR machine (it needs internet). It prompts for your
Unleashed API credentials - the key is hidden as you type, nothing is written to
disk or sent anywhere except Unleashed's own API over HTTPS.

    python3 fetch_unleashed.py --inspect                         # smoke test: show one raw product + report the attribute-set field
    python3 fetch_unleashed.py --out unleashed_products.csv      # full catalogue

Then upload the CSV to Claude.

Only issues GET /Products (read-only). Needs Python 3, no extra libraries.
Get credentials in Unleashed: Integration > API Access.
"""

import os
import sys
import csv
import json
import time
import base64
import hmac
import hashlib
import getpass
import argparse
import urllib.request
import urllib.error

# --- Unleashed API constants (no magic literals scattered through the code) ---
BASE = "https://api.unleashedsoftware.com"
PRODUCTS_PATH = "/Products"
HDR_AUTH_ID = "api-auth-id"
HDR_AUTH_SIG = "api-auth-signature"
PARAM_PAGE_SIZE = "pageSize"
PARAM_INCLUDE_ATTRS = "includeAttributes"
HTTP_FORBIDDEN = 403
PAGE_DELAY_SECONDS = 0.3
SAMPLE_LIMIT = 20

# Top-level product keys that may hold the attribute set (accounts vary).
ATTR_SET_KEYS = ["AttributeSet", "attributeSet", "ProductAttributeSet",
                 "AttributeSetName"]
# If the attribute set is a nested object, the set's display name lives under
# one of these. "SetName" is what Unleashed's /AttributeSets schema uses.
SET_NAME_KEYS = ["SetName", "Name", "AttributeSetName", "GroupName", "Title"]

CSV_COLUMNS = ["Product Code", "Product Description", "Product Group",
               "Product Sub Group", "Attribute Set"]


def sign(query_string, api_key):
    """Unleashed auth: base64(HMAC-SHA256(query_string, api_key)).

    The message MUST be the query string exactly as it appears after the "?"
    in the request URL. Build the URL and the signed string from the same value.
    """
    return base64.b64encode(
        hmac.new(api_key.encode("utf-8"),
                 query_string.encode("utf-8"),
                 hashlib.sha256).digest()).decode("utf-8")


def build_query(page_size, include_attributes):
    query = f"{PARAM_PAGE_SIZE}={page_size}"
    if include_attributes:
        query += f"&{PARAM_INCLUDE_ATTRS}=true"
    return query


def get_page(page, page_size, api_id, api_key, include_attributes=False):
    query = build_query(page_size, include_attributes)
    url = f"{BASE}{PRODUCTS_PATH}/{page}?{query}"
    req = urllib.request.Request(url, method="GET")
    req.add_header(HDR_AUTH_ID, api_id)
    req.add_header(HDR_AUTH_SIG, sign(query, api_key))
    req.add_header("Accept", "application/json")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_page_or_die(page, page_size, api_id, api_key, include_attributes=False):
    """get_page with friendly, actionable error messages."""
    try:
        return get_page(page, page_size, api_id, api_key, include_attributes)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:400]
        hint = ("\n-> 403 usually means the API signature or key is wrong, "
                "or the API ID isn't authorised." if e.code == HTTP_FORBIDDEN
                else "")
        sys.exit(f"HTTP {e.code} on page {page}: {body}{hint}")
    except urllib.error.URLError as e:
        sys.exit(f"Network error on page {page}: {e}\n"
                 "-> Check you're online and can reach api.unleashedsoftware.com")


def name_of(v):
    """Reduce an attribute-set value (string OR nested object) to its name."""
    if v is None:
        return ""
    if isinstance(v, dict):
        for k in SET_NAME_KEYS:
            if v.get(k):
                return str(v[k]).strip()
        return ""
    return str(v).strip()


def attr_set_of(item):
    """Return (set_name, field_present). field_present is True when the product
    object carries an attribute-set key at all, even if its value is blank."""
    for k in ATTR_SET_KEYS:
        if k in item:
            return name_of(item[k]), True
    return "", False


def row_of(item):
    aset, _ = attr_set_of(item)
    return {
        "Product Code": name_of(item.get("ProductCode") or item.get("Code")),
        "Product Description": name_of(item.get("ProductDescription")
                                       or item.get("Description")),
        "Product Group": name_of(item.get("ProductGroup")),
        "Product Sub Group": name_of(item.get("ProductSubGroup")),
        "Attribute Set": aset,
    }


def creds():
    api_id = os.environ.get("UNLEASHED_API_ID")
    api_key = os.environ.get("UNLEASHED_API_KEY")
    if not api_id:
        api_id = input("Unleashed API ID: ").strip()
    if not api_key:
        api_key = getpass.getpass(
            "Unleashed API Key (hidden - paste and press Enter): ").strip()
    if not api_id or not api_key:
        sys.exit("Need both an API ID and an API Key.")
    return api_id, api_key


def report_attr_field(items, label):
    """Print the sample + attribute-set findings for one page of products.
    Returns the number of products whose attribute set is populated."""
    sample = items[0]
    print(f"\n===== RAW JSON OF ONE SAMPLE PRODUCT ({label}) =====")
    print(json.dumps(sample, indent=2, ensure_ascii=False))
    print("===== END SAMPLE =====")

    key = next((k for k in ATTR_SET_KEYS if k in sample), None)
    if key is None:
        print(f"\n[{label}] No attribute-set field among the known keys "
              f"({', '.join(ATTR_SET_KEYS)}).")
        print("Top-level product keys the API returned:")
        print("  " + ", ".join(sorted(sample.keys())))
        return 0

    populated = [(name_of(it.get("ProductCode") or it.get("Code")),
                  attr_set_of(it)[0]) for it in items]
    populated = [(code, val) for code, val in populated if val]
    print(f"\n[{label}] Attribute set is under top-level field '{key}'.")
    print(f"[{label}] Raw value on the sample product: "
          f"{json.dumps(sample.get(key), ensure_ascii=False)}")
    print(f"[{label}] Populated on {len(populated)}/{len(items)} products "
          "on this page. Examples:")
    for code, val in populated[:SAMPLE_LIMIT]:
        print(f"    {code} -> '{val}'")
    if not populated:
        print(f"    (none populated in this sample)")
    return len(populated)


def inspect(args, api_id, api_key):
    print("Smoke test: pulling page 1 (base request, no includeAttributes)...",
          file=sys.stderr)
    data = fetch_page_or_die(1, args.page_size, api_id, api_key,
                             include_attributes=args.include_attributes)
    items = data.get("Items", []) or []
    pag = data.get("Pagination", {}) or {}
    print(f"Connected. {pag.get('NumberOfItems', '?')} products across "
          f"{pag.get('NumberOfPages', '?')} page(s).", file=sys.stderr)
    if not items:
        sys.exit("Page 1 returned no products - nothing to inspect.")

    label = "includeAttributes=true" if args.include_attributes else "base request"
    populated = report_attr_field(items, label)

    # If the field is blank everywhere and we didn't already ask for attributes,
    # try again with includeAttributes=true so we can see if that populates it.
    if populated == 0 and not args.include_attributes:
        print("\nAttribute set blank on every sampled product. Retrying page 1 "
              "with includeAttributes=true to compare...", file=sys.stderr)
        data2 = fetch_page_or_die(1, args.page_size, api_id, api_key,
                                  include_attributes=True)
        items2 = data2.get("Items", []) or []
        if items2:
            populated2 = report_attr_field(items2, "includeAttributes=true")
            print("\nVERDICT: base request left the attribute set blank; "
                  f"includeAttributes=true populated {populated2}/{len(items2)}. "
                  "Run the full pull with --include-attributes."
                  if populated2 else
                  "\nVERDICT: attribute set was blank BOTH ways on this page. "
                  "Either these products genuinely have no set assigned, or the "
                  "field name differs on your plan - send Claude the sample JSON "
                  "above.")
        return

    verdict_flag = " (with --include-attributes)" if args.include_attributes else ""
    print(f"\nVERDICT: attribute set is present and populated on this page"
          f"{verdict_flag}. Safe to run the full pull:"
          f"\n  python3 {os.path.basename(sys.argv[0])} --out unleashed_products.csv"
          + (" --include-attributes" if args.include_attributes else ""))


def full_run(args, api_id, api_key):
    rows = []
    attr_seen = 0
    page = 1
    total_pages = None
    while True:
        data = fetch_page_or_die(page, args.page_size, api_id, api_key,
                                 include_attributes=args.include_attributes)
        items = data.get("Items", []) or []
        pag = data.get("Pagination", {}) or {}
        if total_pages is None:
            total_pages = pag.get("NumberOfPages", 1)
            print(f"Connected. {pag.get('NumberOfItems', '?')} products across "
                  f"{total_pages} page(s).", file=sys.stderr)
            _, present = attr_set_of(items[0]) if items else ("", False)
            if not present:
                print("\n!! No attribute-set field found on the products.\n"
                      "   Run --inspect and send Claude the sample JSON.\n",
                      file=sys.stderr)

        for it in items:
            _, present = attr_set_of(it)
            if present:
                attr_seen += 1
            rows.append(row_of(it))

        print(f"  page {page}/{total_pages} - {len(rows)} products so far",
              file=sys.stderr)
        if args.max_pages and page >= args.max_pages:
            break
        if page >= (total_pages or 1):
            break
        page += 1
        time.sleep(PAGE_DELAY_SECONDS)

    with open(args.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)

    print(f"\nWrote {len(rows)} products to {args.out}", file=sys.stderr)
    empties = sum(1 for r in rows if not r["Attribute Set"].strip())
    if attr_seen == 0:
        print("WARNING: no attribute-set field came through, so every product "
              "shows blank. Don't run the audit on this - run --inspect and "
              "check the field with Claude.", file=sys.stderr)
    else:
        print(f"Of those, {empties} have a blank Attribute Set. "
              f"Upload {args.out} to Claude to build the list.", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", help="Output CSV path (required unless --inspect).")
    ap.add_argument("--page-size", type=int, default=200)
    ap.add_argument("--max-pages", type=int, default=0, help="0 = all pages")
    ap.add_argument("--inspect", action="store_true",
                    help="Page-1 smoke test: dump one product's raw JSON and "
                         "report the attribute-set field. Writes no CSV.")
    ap.add_argument("--include-attributes", action="store_true",
                    help="Send includeAttributes=true so Unleashed returns the "
                         "product's attribute detail.")
    args = ap.parse_args()

    api_id, api_key = creds()

    if args.inspect:
        inspect(args, api_id, api_key)
        return

    if not args.out:
        sys.exit("--out is required for a full run (or use --inspect for the "
                 "page-1 smoke test).")
    full_run(args, api_id, api_key)


if __name__ == "__main__":
    main()
