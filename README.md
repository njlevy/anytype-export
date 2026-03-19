# anytype-export

Export Anytype pages to static HTML with full RTL support.

Opens a browser-based picker so you can choose which pages to export. Outputs a Firebase-ready folder with self-contained HTML files that match Anytype's visual style.

## Install

```bash
pip install markdown requests
```

## Usage

```bash
# Interactive: pick a space → select pages in browser → export
python anytype-export.py

# Skip space selection (partial name match)
python anytype-export.py --space "Toontel"

# Export all pages without the picker
python anytype-export.py --all

# Custom output directory
python anytype-export.py --out ./site

# Use a saved selection from a previous run
python anytype-export.py --selection selection.json
```

## What it does

1. Connects to the local Anytype API (`127.0.0.1:47800`)
2. Lists your spaces and lets you choose one
3. Opens a page picker in your browser with search, select-all, and page previews
4. Fetches markdown for each selected page via the API
5. Converts to HTML with:
   - Automatic RTL detection (Hebrew/Arabic titles → `dir="rtl"`)
   - Anytype-matching CSS (Inter + Heebo fonts, exact spacing/sizing)
   - Resolved inter-page links (`anytype://` → relative `.html` paths)
   - Code blocks forced LTR even in RTL pages
6. Generates `index.html` + `firebase.json`

## Deploy to Firebase

```bash
cd output-directory
firebase deploy
```

## Requirements

- Anytype desktop app running with API enabled
- Python 3.8+
- `requests` and `markdown` packages

## Options

| Flag | Description |
|---|---|
| `--space NAME` | Skip interactive space selection (partial match) |
| `--all` | Export all pages, skip the picker |
| `--out DIR` | Output directory (default: `./public`) |
| `--base-url URL` | Anytype API URL (default: `http://127.0.0.1:47800`) |
| `--api-key KEY` | API key (or set `ANYTYPE_API_KEY` env var) |
| `--port PORT` | Picker server port (default: `8675`) |
| `--selection FILE` | Use a saved `selection.json` instead of the picker |
