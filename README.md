<div align="center">

<a href="https://pygrassreal.ai">
  <img src="assets/logo.png" alt="PyGrassReal Logo" width="220" />
</a>

# PyGrassReal Spatial Bundle (`.p3gz`)
### Self-Contained Offline Package for `.p3g` Pages, `.py3s` / `.py4s` Models & Multimedia

[![Specification](https://img.shields.io/badge/Specification-v1.0-blue.svg)](SPECIFICATION.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![MIME Type](https://img.shields.io/badge/MIME%20(Pending)-application%2Fvnd.pygrassreal.p3gz%2Bzip-yellow.svg)](SPECIFICATION.md)
[![NVIDIA Inception](https://img.shields.io/badge/NVIDIA%20Inception-Program%20Member-76B900?logo=nvidia&logoColor=white)](https://www.nvidia.com/en-us/startups/)
[![NASA Space Apps 2026](https://img.shields.io/badge/NASA%20Space%20Apps-2026%20Global%20Participant-0B3D91?logo=nasa&logoColor=white)](https://www.spaceappschallenge.org/)

**One portable offline file bundling an `index.p3g` declarative page, `.py3s` / `.py4s` 3D/4D assets, pure passive media (images, video, audio, UTF-8 text — no `.svg` or `.pdf`), and optional depth-1 `STORED` `.p3z` media packs — no broken links, no Base64 bloat, and zero HTML/CSS/DOM/JS.**

[📖 Read Specification](SPECIFICATION.md) • [🐍 Reference Tool](python/) • [🧪 Examples](examples/) • [🏛️ Official Platform](https://pygrassreal.ai)

</div>

---

## Ecosystem Role

| Standard | MIME / Scheme | Purpose |
| :--- | :--- | :--- |
| **`.p3gz`** | `application/vnd.pygrassreal.p3gz+zip` *(IANA Pending)* | **Self-contained offline ZIP bundle** packing `mimetype`, `index.p3g`, optional `manifest.json`, passive media/3D assets, and optional depth-1 `STORED` `.p3z` media packs into one file (no `.svg` or `.pdf`). |
| **`.p3z`** | `application/vnd.pygrassreal.p3z+zip` *(IANA Pending)* | **Zero-script passive media pack** organizing `images/`, `video/`, `audio/`, and `text/` with SHA-256 manifest verification (standalone or embedded at depth 1 inside `.p3gz`). |
| **`.p3g`** | `text/vnd.pygrassreal.p3g` *(IANA Pending)* | **Declarative plain-text script** (UTF-8) controlling images, video, audio, HUD controls, scroll timelines, and native vector overlays (`line`/`rect`/`path`). |
| **`.py3s`** | `model/vnd.pygrassreal.py3s` *(IANA Registered)* | **Binary 3D asset container** combining compressed `.spz` 3DGS, 1:1 physics collision mesh, metadata, thumbnail, and optional 3D print package. |
| **`.py4s`** | `model/vnd.pygrassreal.py4s` *(IANA Registered)* | **Binary 4D dynamic asset container** with temporal motion fields and deformable physics collision. |
| **`py3s://`** | Provisional URI Scheme (RFC 7595, IANA Pending) | **OS deep-link scheme** launching native spatial browsers directly without an HTML browser. |

---

## Bundle Layout

```text
demo_site.p3gz (PKZIP 2.0)
├── mimetype                  # Entry 0, STORED, exact ASCII "application/vnd.pygrassreal.p3gz+zip"
├── index.p3g                 # Required entry script (text/vnd.pygrassreal.p3g v1.5)
├── manifest.json             # Optional bundle metadata JSON
└── assets/
    ├── sample_model.py3s
    ├── sample_logo.qoi
    └── media.p3z             # Optional depth-1 STORED passive media pack (SHA-256 verified)
```

---

## Quick Start (Reference Python Tool)

Requires Python 3.10+ (standard library only, zero external dependencies):

```bash
# Pack a folder into a single .p3gz bundle
python python/p3gz_tool.py pack examples/demo_site examples/demo_site.p3gz

# Validate structure, magic bytes, extension whitelist, and anti-zip-bomb limits
python python/p3gz_tool.py validate examples/demo_site.p3gz

# Safely validate and unpack into a folder
python python/p3gz_tool.py unpack examples/demo_site.p3gz ./extracted_demo
```

Run the security & round-trip test suite:

```bash
python -m unittest discover -s python -v
```

---

## Repository Layout

- [`SPECIFICATION.md`](SPECIFICATION.md) — Full `.p3gz` v1.0 specification (English).
- [`python/p3gz_tool.py`](python/p3gz_tool.py) — Zero-dependency reference packer, validator, and safe unpacker.
- [`python/test_p3gz_tool.py`](python/test_p3gz_tool.py) — Unit tests covering round-trips, magic bytes, Zip-Slip, symlinks, encryption, disallowed extensions, and zip-bomb limits.
- [`examples/demo_site/`](examples/demo_site/) — Sample unpacked site directory (`index.p3g`, `manifest.json`, `assets/`).
- [`examples/demo_site.p3gz`](examples/demo_site.p3gz) — Pre-built valid `.p3gz` bundle generated with `p3gz_tool.py`.
- [`LICENSE`](LICENSE) — MIT License.

---

## License & Contact

Released under the [MIT License](LICENSE).  
**PyGrassReal AI** — Prachaya Buapad (`admin@pygrassreal.ai`) · https://pygrassreal.ai
