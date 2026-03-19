#!/usr/bin/env python3
"""
anytype-export — Export Anytype pages to static HTML with RTL support.

Usage:
    python anytype-export.py                    # interactive: pick space → pick pages → export
    python anytype-export.py --space "Toontel"  # skip space selection
    python anytype-export.py --all              # export all pages (skip picker)
    python anytype-export.py --out ./public     # custom output directory

Requires: pip install markdown requests
"""

import argparse
import json
import os
import re
import sys
import time
import webbrowser
import http.server
import threading
import urllib.parse
from pathlib import Path

try:
    import requests
except ImportError:
    print("Missing dependency: requests\n  pip install requests")
    sys.exit(1)

try:
    import markdown
except ImportError:
    print("Missing dependency: markdown\n  pip install markdown")
    sys.exit(1)


# ── Config ──────────────────────────────────────────────────────────────────

DEFAULT_BASE = "http://127.0.0.1:47800"
API_PREFIX = "/v1"

SCRIPT_DIR = Path(__file__).parent.resolve()
CSS_PATH = SCRIPT_DIR / "assets" / "anytype-style.css"
PICKER_PATH = SCRIPT_DIR / "assets" / "picker.html"


# ── Anytype API client ─────────────────────────────────────────────────────

class AnytypeAPI:
    def __init__(self, base_url=DEFAULT_BASE, api_key=None):
        self.base = base_url.rstrip("/") + API_PREFIX
        self.session = requests.Session()
        if api_key:
            self.session.headers["Authorization"] = f"Bearer {api_key}"

    def list_spaces(self):
        r = self.session.get(f"{self.base}/spaces")
        r.raise_for_status()
        return r.json()["data"]

    def search_space(self, space_id, types=None, query=None):
        body = {}
        if types:
            body["types"] = types
        if query:
            body["query"] = query
        r = self.session.post(f"{self.base}/spaces/{space_id}/search", json=body)
        r.raise_for_status()
        return r.json()["data"]

    def get_object(self, space_id, object_id, fmt="md"):
        r = self.session.get(f"{self.base}/spaces/{space_id}/objects/{object_id}", params={"format": fmt})
        r.raise_for_status()
        return r.json()


# ── RTL detection ──────────────────────────────────────────────────────────

def is_rtl(text):
    """Check if text starts with an RTL character (first strong directional char)."""
    for ch in text:
        cp = ord(ch)
        # Hebrew
        if 0x0591 <= cp <= 0x05F4:
            return True
        # Arabic
        if 0x0600 <= cp <= 0x06FF:
            return True
        # Latin (LTR)
        if 0x0041 <= cp <= 0x005A or 0x0061 <= cp <= 0x007A:
            return False
        # skip digits, punctuation, whitespace (neutral)
    return False


# ── Slug / filename ─────────────────────────────────────────────────────────

def slugify(name):
    """
    Create a filename-safe slug. Keep Hebrew/Arabic characters,
    replace spaces with hyphens, lowercase Latin, strip the rest.
    """
    slug = name.strip()
    slug = re.sub(r'\s+', '-', slug)
    # keep Hebrew, Arabic, Latin alphanumeric, hyphens
    slug = re.sub(r'[^\u0591-\u05F4\u0600-\u06FFa-zA-Z0-9\-]', '', slug)
    slug = slug.lower() if slug.isascii() else slug
    return slug or "untitled"


# ── Link resolution ─────────────────────────────────────────────────────────

ANYTYPE_LINK_RE = re.compile(
    r'anytype://object\?objectId=([^&\s)]+)&spaceId=[^)\s]+'
)


def resolve_links(md_text, id_to_filename):
    """Replace anytype:// links with relative HTML paths."""
    def replacer(m):
        obj_id = m.group(1)
        return id_to_filename.get(obj_id, "#")
    return ANYTYPE_LINK_RE.sub(replacer, md_text)


# ── HTML generation ─────────────────────────────────────────────────────────

def load_css():
    if CSS_PATH.exists():
        return CSS_PATH.read_text(encoding="utf-8")
    print(f"Warning: CSS not found at {CSS_PATH}, using minimal fallback")
    return "body { font-family: sans-serif; max-width: 704px; margin: 0 auto; padding: 40px 16px; }"


HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="{lang}" dir="{direction}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&family=Heebo:wght@300;400;600;700&display=swap" rel="stylesheet">
    <style>
{css}
    </style>
</head>
<body>
    <div class="blocks">
        {body}
    </div>
</body>
</html>"""


def make_page_html(title, body_html, css):
    direction = "rtl" if is_rtl(title) else "ltr"
    lang = "he" if direction == "rtl" else "en"
    return HTML_TEMPLATE.format(
        lang=lang,
        direction=direction,
        title=title,
        css=css,
        body=body_html,
    )


def make_index_html(space_name, pages, css):
    """Generate an index page listing all exported pages."""
    links = []
    for p in sorted(pages, key=lambda x: x["name"]):
        links.append(f'<li><a href="{urllib.parse.quote(p["filename"])}">{p["name"]}</a></li>')

    body = f"<h1>{space_name}</h1>\n<ul>\n" + "\n".join(links) + "\n</ul>"
    direction = "rtl" if is_rtl(space_name) else "ltr"
    lang = "he" if direction == "rtl" else "en"

    return HTML_TEMPLATE.format(
        lang=lang,
        direction=direction,
        title=space_name,
        css=css,
        body=body,
    )


# ── Picker server ──────────────────────────────────────────────────────────

def run_picker(space_id, space_name, pages_data, port=8675):
    """
    Serve the HTML picker, wait for the user to POST their selection back,
    then return the list of selected page dicts.
    """
    if not PICKER_PATH.exists():
        print(f"Error: picker template not found at {PICKER_PATH}")
        sys.exit(1)

    template = PICKER_PATH.read_text(encoding="utf-8")

    # Build the pages JSON for the picker
    picker_pages = []
    for p in pages_data:
        modified = ""
        created = ""
        for prop in p.get("properties", []):
            if prop.get("key") == "last_modified_date":
                modified = prop.get("date", "")
            elif prop.get("key") == "created_date":
                created = prop.get("date", "")
        picker_pages.append({
            "id": p["id"],
            "name": p["name"],
            "snippet": p.get("snippet", ""),
            "last_modified": modified,
            "created": created,
        })

    html = template.replace("__PAGES_JSON__", json.dumps(picker_pages, ensure_ascii=False))
    html = html.replace("__SPACE_ID__", space_id)
    html = html.replace("__SPACE_NAME__", space_name)

    # Inject a POST-back mechanism so the picker sends selection back to us
    # instead of downloading a JSON file
    postback_js = """
    <script>
    // Override the export function to POST back to our local server
    (function() {
        const origExport = window.exportSelection;
        window.exportSelection = function() {
            const data = {
                space_id: SPACE_ID,
                space_name: SPACE_NAME,
                selected_pages: PAGES.filter(p => selected.has(p.id)).map(p => ({
                    id: p.id,
                    name: p.name
                })),
                exported_at: new Date().toISOString()
            };
            fetch('/selection', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(data)
            }).then(() => {
                document.body.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100vh;font-family:Inter,sans-serif;font-size:18px;color:#252525;">Selection received — you can close this tab.</div>';
            });
        };
    })();
    </script>
    """
    html = html.replace("</body>", postback_js + "</body>")

    selection_result = {"data": None}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))

        def do_POST(self):
            if self.path == "/selection":
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length)
                selection_result["data"] = json.loads(body)
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"OK")

        def log_message(self, format, *args):
            pass  # silence the logs

    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    url = f"http://127.0.0.1:{port}"
    print(f"\n  Picker opened at {url}")
    print("  Select your pages and click 'Export selected'.\n")
    webbrowser.open(url)

    # Poll until we get the selection
    while selection_result["data"] is None:
        time.sleep(0.3)

    server.shutdown()
    return selection_result["data"]["selected_pages"]


# ── Main export logic ──────────────────────────────────────────────────────

def pick_space(api, name_hint=None):
    """Let the user choose a space. Returns (space_id, space_name)."""
    spaces = api.list_spaces()
    if not spaces:
        print("No spaces found in Anytype.")
        sys.exit(1)

    if name_hint:
        for s in spaces:
            if name_hint.lower() in s["name"].lower():
                return s["id"], s["name"]
        print(f"No space matching '{name_hint}'. Available:")
        for i, s in enumerate(spaces):
            print(f"  {i + 1}. {s['name']}")
        sys.exit(1)

    if len(spaces) == 1:
        s = spaces[0]
        print(f"Using space: {s['name']}")
        return s["id"], s["name"]

    print("Available spaces:")
    for i, s in enumerate(spaces):
        print(f"  {i + 1}. {s['name']}")
    while True:
        try:
            choice = int(input("\nSelect a space (number): ")) - 1
            if 0 <= choice < len(spaces):
                return spaces[choice]["id"], spaces[choice]["name"]
        except (ValueError, EOFError):
            pass
        print("Invalid choice, try again.")


def export_pages(api, space_id, space_name, selected_pages, out_dir):
    """
    Fetch markdown for each selected page, convert to HTML, write to out_dir.
    """
    css = load_css()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Build ID → filename map for link resolution
    id_to_filename = {}
    page_meta = []
    for p in selected_pages:
        fname = slugify(p["name"]) + ".html"
        id_to_filename[p["id"]] = fname
        page_meta.append({"id": p["id"], "name": p["name"], "filename": fname})

    # Fetch and convert each page
    for pm in page_meta:
        print(f"  Exporting: {pm['name']}")
        obj = api.get_object(space_id, pm["id"], fmt="md")
        name = obj.get("name", pm["name"])
        md_text = obj.get("markdown", "")

        # Inject title if not already present
        first_line = md_text.split("\n", 1)[0].strip() if md_text else ""
        if not first_line.startswith("#") or name not in first_line:
            md_text = f"# {name}\n\n{md_text}"

        # Resolve anytype:// links
        md_text = resolve_links(md_text, id_to_filename)

        # Convert markdown → HTML
        body_html = markdown.markdown(md_text, extensions=["tables", "fenced_code", "toc"])
        page_html = make_page_html(name, body_html, css)

        (out / pm["filename"]).write_text(page_html, encoding="utf-8")

    # Generate index
    index_html = make_index_html(space_name, page_meta, css)
    (out / "index.html").write_text(index_html, encoding="utf-8")

    # Generate firebase.json (sibling to public/)
    firebase_config = {
        "hosting": {
            "public": out.name,
            "ignore": ["firebase.json", "**/.*"],
            "headers": [{"source": "**", "headers": [{"key": "Cache-Control", "value": "max-age=3600"}]}],
        }
    }
    firebase_path = out.parent / "firebase.json"
    firebase_path.write_text(json.dumps(firebase_config, indent=2), encoding="utf-8")

    print(f"\n  Exported {len(page_meta)} pages to {out}/")
    print(f"  Firebase config at {firebase_path}")
    print(f"  Deploy with: cd {out.parent} && firebase deploy")


# ── CLI ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Export Anytype pages to static HTML with RTL support."
    )
    parser.add_argument("--space", help="Space name (partial match). Skips interactive space selection.")
    parser.add_argument("--all", action="store_true", help="Export all pages (skip the picker).")
    parser.add_argument("--out", default="./public", help="Output directory (default: ./public)")
    parser.add_argument("--base-url", default=DEFAULT_BASE, help=f"Anytype API URL (default: {DEFAULT_BASE})")
    parser.add_argument("--api-key", default=os.environ.get("ANYTYPE_API_KEY", ""), help="Anytype API key (or set ANYTYPE_API_KEY env var)")
    parser.add_argument("--port", type=int, default=8675, help="Local port for the picker server (default: 8675)")
    parser.add_argument("--selection", help="Path to a selection.json file (skip the picker, use pre-saved selection).")
    args = parser.parse_args()

    api = AnytypeAPI(base_url=args.base_url, api_key=args.api_key or None)

    # Test connection
    try:
        spaces = api.list_spaces()
    except requests.ConnectionError:
        print(f"Cannot connect to Anytype at {args.base_url}")
        print("Make sure Anytype is running and the API is enabled.")
        sys.exit(1)

    space_id, space_name = pick_space(api, args.space)
    print(f"Space: {space_name}")

    # Get pages
    pages = api.search_space(space_id, types=["page"])
    if not pages:
        print("No pages found in this space.")
        sys.exit(0)

    print(f"Found {len(pages)} pages.")

    # Select pages
    if args.selection:
        # Use a pre-saved selection file
        sel = json.loads(Path(args.selection).read_text())
        selected = sel["selected_pages"]
    elif args.all:
        selected = [{"id": p["id"], "name": p["name"]} for p in pages]
    else:
        selected = run_picker(space_id, space_name, pages, port=args.port)

    if not selected:
        print("No pages selected.")
        sys.exit(0)

    print(f"\nExporting {len(selected)} pages...")
    export_pages(api, space_id, space_name, selected, args.out)


if __name__ == "__main__":
    main()
