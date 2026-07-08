# fetch unleashed

Pull your Searay product catalogue from the [Unleashed](https://www.unleashedsoftware.com/) inventory API into a CSV for an **attribute-set audit**.

The script is a single stdlib-only Python file — no dependencies, no build step. It issues read-only `GET /Products` requests and writes a fixed 5-column CSV you can upload to Claude.

## Requirements

- Python 3
- Internet access to `api.unleashedsoftware.com`
- Unleashed API credentials (**Integration → API Access**)

## Setup

Credentials can be provided via environment variables or an interactive prompt (the API key is hidden as you type):

```bash
export UNLEASHED_API_ID="your-api-id"
export UNLEASHED_API_KEY="your-api-key"
```

Alternatively, the script will prompt for both values when they are not set.

## Usage

### 1. Smoke test (recommended first)

Confirms authentication and shows which API field holds the attribute set:

```bash
python3 fetch_unleashed.py --inspect
```

If attribute sets are blank on the base request, the script automatically retries with `includeAttributes=true` and tells you whether to use `--include-attributes` for the full pull.

### 2. Full catalogue export

```bash
python3 fetch_unleashed.py --out unleashed_products.csv
```

If `--inspect` reported that `includeAttributes=true` is needed:

```bash
python3 fetch_unleashed.py --out unleashed_products.csv --include-attributes
```

### 3. Partial export (testing)

```bash
python3 fetch_unleashed.py --out sample.csv --max-pages 1
```

## Options

| Flag | Default | Description |
|------|---------|-------------|
| `--out PATH` | — | Output CSV path (required for a full run) |
| `--inspect` | off | Page-1 smoke test; dumps one raw product JSON and reports the attribute-set field |
| `--include-attributes` | off | Send `includeAttributes=true` so Unleashed returns attribute detail |
| `--page-size N` | `200` | Products per API page |
| `--max-pages N` | `0` (all) | Stop after N pages; useful for quick tests |

Progress and warnings go to **stderr**; only the CSV is written as data output.

## Output

The CSV is UTF-8 with BOM (Excel-friendly) and has these columns:

| Column | Source |
|--------|--------|
| Product Code | `ProductCode` or `Code` |
| Product Description | `ProductDescription` or `Description` |
| Product Group | `ProductGroup` |
| Product Sub Group | `ProductSubGroup` |
| Attribute Set | Detected from several possible API field names |

If no attribute-set field is found in the API response, the script warns on stderr — do not run the audit on that output. Use `--inspect` and share the sample JSON to adapt the field detection.

## Workflow

1. Run `--inspect` to confirm auth and attribute-set detection.
2. Run a full export with `--out unleashed_products.csv`.
3. Upload the CSV to Claude for the attribute-set audit.

Generated CSV files are gitignored (see `.gitignore`).

## Security

- **Read-only:** only `GET /Products` requests are made.
- **Credentials stay local:** API ID/key are read from env vars or stdin; nothing is written to disk except the output CSV.
- **Do not commit** `.env` files or exported CSVs.
