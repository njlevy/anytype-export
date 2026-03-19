---
name: anytype-export
description: "Export Anytype pages to static HTML with full RTL support, matching Anytype's visual style. Outputs a Firebase-ready folder. Use this skill whenever the user says 'export anytype', 'publish my pages', 'export to firebase', 'make a website from anytype', 'publish to html', 'export to html', or wants to turn Anytype content into a static website. Also trigger when the user mentions publishing Hebrew/Arabic Anytype content, or asks about hosting Anytype pages on Firebase, Netlify, Vercel, or any static host."
---

# Anytype → Static HTML Exporter

Export pages from Anytype spaces into styled, self-contained HTML files ready for Firebase hosting. Handles Hebrew/Arabic RTL automatically, resolves inter-page links, and matches Anytype's visual design.

## How it works

1. **Ask which space** to export from using the Anytype MCP (`API-list-spaces`)
2. **Show the picker** — generate an interactive HTML page where the user selects which pages to export
3. **Read the selection** — the picker downloads a `selection.json` with the chosen page IDs
4. **Pull selected pages** from Anytype (`API-get-object` with `format=md`)
5. **Build a link map** — Anytype markdown contains `anytype://object?objectId=<id>&spaceId=<id>` links. Map each object ID to its output filename so inter-page links work
6. **Convert each page** — markdown → HTML, replacing `anytype://` links with relative paths
7. **Detect direction** — if the page title's first strong character is Hebrew/Arabic, the page gets `dir="rtl"` and `lang="he"`
8. **Style to match Anytype** — use the CSS in `assets/anytype-style.css` (embedded in each HTML file)
9. **Output structure** — Firebase-ready `public/` folder with `firebase.json` and `index.html`

## Step-by-step

### Step 1: Identify the space

```
Use API-list-spaces to show the user their spaces.
Ask which one to export (or accept from the user's prompt).
```

### Step 2: Show the page picker

```
Use API-search-space with types=["page"] to get all pages in the space.
```

Build a pages array from the results with these fields per page:
```json
{"id": "...", "name": "...", "snippet": "...", "last_modified": "ISO date", "created": "ISO date"}
```

Read the picker template from `assets/picker.html` and replace:
- `__PAGES_JSON__` → the JSON array of pages (no wrapping quotes — it's a JS variable)
- `__SPACE_ID__` → the space ID string
- `__SPACE_NAME__` → the space name string

Save the populated picker to the user's workspace and present it to the user:
```
"Here's a picker for your pages — open it, check the ones you want to export, and click 'Export selected'. Then share the downloaded selection.json with me."
```

### Step 3: Read the selection

When the user shares `selection.json` (or you read it from their Downloads), it contains:
```json
{
  "space_id": "...",
  "space_name": "...",
  "selected_pages": [{"id": "...", "name": "..."}],
  "exported_at": "ISO timestamp"
}
```

Use only the `selected_pages` list for the export. If the user says "export all" or "select all", skip the picker and export everything.

### Step 4: Pull selected page objects

```
For each selected page, call API-get-object with format=md.
```

### Step 5: Build the ID → filename map

For each page, create a mapping:
- Key: the object's `id` (e.g., `bafyreiaxsw3...`)
- Value: the output filename (slugified page name + `.html`)

Slugifying rules: keep Hebrew/Arabic characters, replace spaces with hyphens, lowercase Latin chars, strip special characters except hyphens. If the slug is empty, use "untitled".

### Step 6: Fetch markdown and convert

For each page:
1. Call `API-get-object` with `format=md` to get the `.markdown` field
2. Replace all `anytype://object?objectId=<ID>&spaceId=<SID>` URLs with the relative HTML filename from the link map. Use regex: `anytype://object\?objectId=([^&]+)&spaceId=[^)]+`
3. Convert markdown to HTML using Python's `markdown` library (install with `pip install markdown --break-system-packages` if needed). Use extensions: `tables`, `fenced_code`, `toc`
4. Wrap in the full HTML template (see below)

### Step 7: Detect RTL

Check the page title for the first "strong directional" character:
- Hebrew range: `\u0591-\u05F4`
- Arabic range: `\u0600-\u06FF`
- Skip digits, punctuation, whitespace (they're neutral)

If the first strong char is RTL → `dir="rtl"`, `lang="he"`. Otherwise `dir="ltr"`, `lang="en"`.

### Step 8: Generate the HTML

Use this template structure. Read `assets/anytype-style.css` and embed it inline in each HTML file (self-contained, no external dependencies except Google Fonts):

```html
<!DOCTYPE html>
<html lang="{lang}" dir="{direction}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{page_title}</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&family=Heebo:wght@300;400;600;700&display=swap" rel="stylesheet">
    <style>
    {contents of assets/anytype-style.css}
    </style>
</head>
<body>
    <div class="blocks">
        {converted_html}
    </div>
</body>
</html>
```

### Step 9: Generate index.html

Create an `index.html` that lists all exported pages grouped by space, with links. Use LTR direction for the index unless all pages are RTL.

### Step 8: Generate firebase.json

```json
{
  "hosting": {
    "public": "public",
    "ignore": ["firebase.json", "**/.*"],
    "headers": [{
      "source": "**",
      "headers": [{"key": "Cache-Control", "value": "max-age=3600"}]
    }]
  }
}
```

### Step 9: Save everything

Output structure:
```
public/
├── index.html
├── {space-slug}/
│   ├── {page-slug}.html
│   ├── {page-slug}.html
│   └── ...
└── firebase.json (sibling to public/)
```

Save to the user's workspace folder. Present the files to the user and tell them they can deploy with `firebase deploy` from that directory.

## Important notes

- **Self-contained HTML**: Each page must work as a standalone file. Inline all CSS. The only external resource is Google Fonts (graceful fallback to system fonts).
- **Code blocks always LTR**: Even in RTL pages, `<pre>` and `<code>` elements get `direction: ltr`.
- **Numbered lists in RTL**: Use `unicode-bidi: bidi-override` on list markers to prevent period flipping (`.1` vs `1.`).
- **Link resolution is best-effort**: If a linked page isn't in the export set, keep the link text but remove the href (or point to `#`).
- **The `markdown` Python library** should already be installed. If not: `pip install markdown --break-system-packages`.
