# PyGrassReal `.p3gz` Self-Contained Spatial Bundle Specification

- **Media Type:** `application/vnd.pygrassreal.p3gz+zip` *(IANA Registration Pending)*
- **Structured Syntax Suffix:** `+zip` (RFC 6839)
- **Specification Version:** `1.0`
- **File Extension:** `.p3gz`
- **Developer / Change Controller:** PyGrassReal AI (`Prachaya Buapad`, `admin@pygrassreal.ai`)
- **License:** MIT (see [`LICENSE`](LICENSE))

---

## 1. Overview & Ecosystem Role

`.p3gz` (`application/vnd.pygrassreal.p3gz+zip`) is a **self-contained offline package format** (following the EPUB / ODF / USDZ single-file bundle pattern) that packages a declarative `.p3g` entry script (`index.p3g`) together with its referenced `.py3s`/`.py4s` 3D/4D models, pure passive media (raster images, video, audio, and UTF-8 plain text), and optional depth-1 embedded `.p3z` passive media packs (`STORED (0)` only, recursively SHA-256 validated) inside a single strict PKZIP 2.0 archive.

Unlike HTML pages that break when moved offline or bloat by ~33% with Base64 data URIs, `.p3gz` delivers an entire interactive spatial experience in **one portable file** with zero HTML, CSS, DOM, JavaScript, XML/SVG, or PDF.

| Standard | Media Type / Scheme | Role |
| :--- | :--- | :--- |
| **`.p3gz`** | `application/vnd.pygrassreal.p3gz+zip` *(IANA Pending)* | **Self-contained offline ZIP bundle** containing `mimetype`, `index.p3g`, optional `manifest.json`, passive media/3D assets, and optional depth-1 `STORED` `.p3z` media packs (no `.svg` or `.pdf`). |
| **`.p3z`** | `application/vnd.pygrassreal.p3z+zip` *(IANA Pending)* | **Zero-script passive media pack** organizing `images/`, `video/`, `audio/`, and `text/` with SHA-256 manifest verification (usable standalone or embedded at depth 1 inside `.p3gz`). |
| **`.p3g`** | `text/vnd.pygrassreal.p3g` *(IANA Pending)* | **Declarative plain-text script** (UTF-8) controlling images, video, audio, HUD widgets, scroll timelines, and native vector overlays (`line`/`rect`/`path`). |
| **`.py3s`** | `model/vnd.pygrassreal.py3s` *(IANA Registered)* | **Binary 3D asset container** combining compressed `.spz` 3DGS, 1:1 physics collision mesh, metadata, thumbnail, and optional 3D print package. |
| **`.py4s`** | `model/vnd.pygrassreal.py4s` *(IANA Registered)* | **Binary 4D dynamic asset container** with temporal motion fields and deformable physics collision. |
| **`py3s://`** | Provisional URI Scheme (RFC 7595, IANA Pending) | **OS deep-link scheme** launching native spatial browsers directly without an HTML browser. |

---

## 2. Media Type, Magic Bytes & Packaging Format

- **Media Type:** `application/vnd.pygrassreal.p3gz+zip` *(IANA Registration Pending, structured `+zip` suffix per RFC 6839)*
- **File Extension:** `.p3gz`
- **Container Format:** Standard PKZIP 2.0 archive using UTF-8 entry names and forward slashes (`/`) as path separators.
- **Entry 0 (`mimetype`) Requirement (EPUB/ODF Convention):**
  - MUST be the very first entry in the archive (index `0`).
  - Entry name MUST be exactly `mimetype` (8 ASCII bytes).
  - Compression method MUST be `STORED` (`0`, uncompressed).
  - Local file header extra field length MUST be `0` (`extra = b""`).
  - Content MUST be the exact 36-byte ASCII string `application/vnd.pygrassreal.p3gz+zip` with no trailing newline or whitespace.
  - Resultant fixed magic signature:
    - Offset `0`: `0x50 0x4B 0x03 0x04` (`"PK\x03\x04"`)
    - Offset `30`: ASCII `"mimetypeapplication/vnd.pygrassreal.p3gz+zip"`

---

## 3. Archive Directory Layout & Required Files

```text
demo_site.p3gz (PKZIP 2.0)
├── mimetype                  # REQUIRED — Entry 0, STORED, exact 36 ASCII bytes
├── index.p3g                 # REQUIRED — Root declarative entry script (UTF-8, <= 64 KiB)
├── manifest.json             # OPTIONAL — UTF-8 JSON object metadata (<= 64 KiB)
└── assets/                   # OPTIONAL — Referenced relative passive media, 3D/4D assets & depth-1 .p3z packs
    ├── sample_model.py3s
    ├── sample_logo.qoi
    ├── media.p3z             # OPTIONAL — STORED (0) only, max nesting depth 1, SHA-256 validated
    ├── intro.mp4
    └── ambient.ogg
```

- **`mimetype` (REQUIRED):** Exact specification in Section 2.
- **`index.p3g` (REQUIRED):** Root entry script conforming to `text/vnd.pygrassreal.p3g` v1.5:
  - Valid UTF-8, max `65,536` bytes (`64 KiB`).
  - MUST reject NUL (`0x00`), C0 control characters (`0x01..0x1F` except HT `0x09`, LF `0x0A`, and CR `0x0D`), and DEL (`0x7F`).
  - MUST reject binary container magic prefixes `"P3G1"`, `"PY3S"`, and `"PY4S"`.
- **`manifest.json` (OPTIONAL):** Valid UTF-8 JSON object, max `65,536` bytes (`64 KiB`). Recommended keys:
  - `format`: `"p3gz"`
  - `version`: `"1.0"`
  - `title`: human-readable bundle title
  - `author`: author or organization name
  - `entry`: `"index.p3g"`
  - `mediaType`: `"application/vnd.pygrassreal.p3gz+zip"`
- **Bundled Asset Files (OPTIONAL):** Stored under relative paths (e.g., `assets/...`) referenced directly from `index.p3g`. Pre-compressed binary formats and embedded media packs (`.p3z`, `.py3s`, `.py4s`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.mp4`, `.webm`, `.ogg`, `.opus`, `.mp3`, `.m4a`) SHOULD use `STORED (0)` — and **`.p3z` MUST use `STORED (0)`** to avoid double-DEFLATE processing; text/uncompressed formats (`.p3g`, `.json`, `.txt`, `.qoi`, `.wav`) SHOULD use `DEFLATE (8)`.

---

## 4. Allowed File Extension Whitelist

Only the following root special filenames and lowercase file extensions are permitted inside a conformant `.p3gz` archive:

| Category | Allowed Names / Extensions |
| :--- | :--- |
| **Root special files** | `mimetype`, `index.p3g`, `manifest.json` |
| **Declarative scripts** | `.p3g` |
| **3D / 4D model assets** | `.py3s`, `.py4s`, `.spz`, `.splat` |
| **Passive media pack** | `.p3z` *(`STORED (0)` only, max nesting depth `1`, recursively validated with SHA-256 manifest)* |
| **Images (passive raster)** | `.qoi`, `.png`, `.jpg`, `.jpeg`, `.webp` |
| **Plain text** | `.txt` *(valid UTF-8, `<= 2 MiB`, no NUL/C0/DEL control chars except `\t`, `\n`, `\r`)* |
| **Video & audio** | `.mp4`, `.webm`, `.ogg`, `.opus`, `.mp3`, `.wav`, `.m4a` |

**Explicitly Forbidden:** Active documents, XML/markup, executables, general scripts, HTML/JS/CSS, WebAssembly, and arbitrary nested archives — including **`.svg`** (use native `.p3g` `line`/`rect`/`path` vector commands instead), **`.pdf`** (may carry PDF JavaScript/Launch Actions/XFA), `.exe`, `.dll`, `.so`, `.dylib`, `.bat`, `.ps1`, `.sh`, `.js`, `.html`, `.htm`, `.css`, `.xml`, `.zip`, `.p3gz`, `.jar`, `.wasm`, nested `.p3z` inside `.p3z` (nesting depth > `1`), or any extension not listed above.

---

## 5. Security & Anti-Zip-Bomb Requirements

Conformant packers, validators, and browsers MUST enforce all limits and safety invariants below:

| Limit Constant | Value |
| :--- | :--- |
| `MAX_ENTRIES` | `2,500` entries |
| `MAX_ARCHIVE_BYTES` | `256 MiB` (`268,435,456` bytes) |
| `MAX_UNCOMPRESSED_TOTAL_BYTES` | `512 MiB` (`536,870,912` bytes) |
| `MAX_SINGLE_ENTRY_BYTES` | `192 MiB` (`201,326,592` bytes) |
| `MAX_INDEX_P3G_BYTES` | `64 KiB` (`65,536` bytes) |
| `MAX_MANIFEST_JSON_BYTES` | `64 KiB` (`65,536` bytes) |
| `MAX_TEXT_ENTRY_BYTES` | `2 MiB` (`2,097,152` bytes) |
| `MAX_COMPRESSION_RATIO` | `100.0` (enforced for uncompressed entries `> 1 MiB`) |

Additional mandatory checks:
1. **Zip-Slip & Path Sanitization:** Reject empty paths, leading `/`, backslashes `\`, colons `:`, path segments `.` or `..`, NUL bytes, C0 control characters (`0x00..0x1F`), and DEL (`0x7F`). During extraction, verify the canonical destination path stays strictly inside the target extraction directory.
2. **Duplicate Entries:** Reject any archive containing duplicate entry names (case-sensitive exact match).
3. **No Symlinks:** Reject POSIX symlink entries (`(external_attr >> 16) & 0o170000 == 0o120000`).
4. **No Encryption:** Reject encrypted ZIP entries (general purpose bit flag bit `0`).
5. **Allowed Compression Methods:** Only `STORED (0)` and `DEFLATE (8)` are permitted.
6. **Streaming Byte Count Verification:** Count actual decompressed bytes while reading (never trust ZIP header `file_size` alone) and abort immediately if any single-entry, ratio, or total limit is exceeded.
7. **Zero-XML / Zero-HTML / Zero-PDF / Zero-JS & Compiler Isolation:** `.p3gz` archives carry no executable code, XML/SVG, PDF, or HTML/CSS/DOM/JS, never invoke a local parametric compiler on untrusted bundles, and validate all embedded `.p3g` scripts under the `text/vnd.pygrassreal.p3g` v1.5 sandbox rules.
8. **Embedded `.p3z` Depth-1 Security Guard:** Any embedded `.p3z` entry inside `.p3gz` MUST use `STORED (0)` compression (no double-DEFLATE), pass full recursive `.p3z` header (`application/vnd.pygrassreal.p3z+zip`), path, 4-category extension (`images/`, `video/`, `audio/`, `text/`), UTF-8 control-character, anti-zip-bomb, and 1:1 SHA-256 `manifest.json` verification, forbid further nesting (max nesting depth `1`), and count its entries and decompressed bytes toward the outer archive's cumulative `MAX_ENTRIES` (`2,500`) and `MAX_UNCOMPRESSED_TOTAL_BYTES` (`512 MiB`) budgets.

---

## 6. Reference Tooling & Interoperability

This repository provides a zero-dependency Python 3 reference tool at [`python/p3gz_tool.py`](python/p3gz_tool.py):

```bash
# Pack a directory containing index.p3g (and optional manifest.json / assets/)
python python/p3gz_tool.py pack examples/demo_site examples/demo_site.p3gz

# Validate magic bytes, mimetype, extension whitelist, scripts, and anti-zip-bomb bounds
python python/p3gz_tool.py validate examples/demo_site.p3gz

# Validate first, then safely extract to a destination directory
python python/p3gz_tool.py unpack examples/demo_site.p3gz out_dir
```

Conformant desktop/web viewers (such as PyGrassReal Spatial Browser) validate `.p3gz` bundles before mounting `index.p3g` and resolving relative asset references solely from within the validated bundle sandbox.
