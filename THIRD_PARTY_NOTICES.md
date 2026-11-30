# Third-party notices

PaperScroll's own code is MIT-licensed (see [LICENSE](LICENSE)). It bundles or uses the following.

## Bundled in this repository

| Component | Where | License |
|---|---|---|
| Crimson Pro (fonts) | `web/fonts/CrimsonPro-*.woff2` | SIL Open Font License 1.1 — © The Crimson Pro Project Authors |
| Atkinson Hyperlegible (fonts) | `web/fonts/AtkinsonHyperlegible-*.woff2` | SIL Open Font License 1.1 — © Braille Institute of America |
| IBM Plex Mono (fonts) | `web/fonts/IBMPlexMono-*.woff2` | SIL Open Font License 1.1 — © IBM Corp. |
| hyphen (JavaScript hyphenation) | `web/vendor/hyphen.js` | ISC — © Yevhen Tiurin, see `web/vendor/hyphen-LICENSE.txt` |
| KaTeX (formula rendering in the full-text reader) | `web/vendor/katex/` | MIT — © Khan Academy and other contributors, see `web/vendor/katex/LICENSE.txt` |
| pdf.js (PDF pages in the full-text reader) | `web/vendor/pdfjs/` | Apache-2.0 — © Mozilla Foundation, see `web/vendor/pdfjs/LICENSE.txt` |
| en-US hyphenation patterns | `web/vendor/hyphen-en-us.js` | distributed with the `hyphen` npm package (ISC); patterns originate from the TeX `hyph-utf8` project (hyph-en-us) |
| Venue level table | `server/paperscroll/venue_tiers.json` | derived from the CCF recommended list via [CCFrank4dblp](https://github.com/WenyanLiu/CCFrank4dblp) data files (MIT) and the [CORE/ICORE](https://portal.core.edu.au/conf-ranks/) conference export; rankings belong to CCF and CORE |

The font files are subsets of the official releases; the full OFL text is at <https://openfontlicense.org>.

## Downloaded or installed at runtime / build time

| Component | License |
|---|---|
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (embedding model, via fastembed) | Apache-2.0 |
| FastAPI, Uvicorn, httpx, NumPy, fastembed (Python dependencies) | MIT / BSD / Apache-2.0 |
| Capacitor and plugins (Android shell) | MIT |
| AndroidX libraries | Apache-2.0 |
| python-zeroconf (local-network discovery) | LGPL-2.1-or-later |

## Bundled in the desktop app (Windows installer / app folder)

The desktop build packs a Python runtime and the server's dependencies with PyInstaller:

| Component | License |
|---|---|
| CPython | PSF License |
| FastAPI, Starlette, Pydantic, Uvicorn, httpx, NumPy | MIT / BSD |
| fastembed, tokenizers, huggingface_hub | Apache-2.0 |
| ONNX Runtime | MIT |
| Pillow | MIT-CMU (HPND) |
| python-zeroconf | LGPL-2.1-or-later — shipped as unmodified `.py` files in `_internal/zeroconf/`, which you may replace |
| pystray | LGPL-3.0 — shipped as unmodified `.py` files in `_internal/pystray/`, which you may replace |
| pywebview (app window) | BSD-3-Clause |
| pypdfium2 / PDFium (first PDF page as the picture of papers without a figure) | Apache-2.0 or BSD-3-Clause / BSD-3-Clause |
| pythonnet, clr-loader, bottle, proxy_tools | MIT |
| Microsoft WebView2 SDK (`Microsoft.Web.WebView2.*.dll`, `WebView2Loader.dll`) | BSD-style license from Microsoft; the WebView2 *runtime* itself is part of Windows and not bundled |
| PyInstaller bootloader | GPL-2.0 with an exception that allows distributing it with any program |
| Microsoft Visual C++ runtime (`msvcp140*.dll`, `vcruntime140*.dll`) | redistributable under the Visual Studio license terms |

The installer is built with [Inno Setup](https://jrsoftware.org/isinfo.php) (free, Inno Setup License).
Sources of every component are available from their project pages.

## jsQR (`app/shell/vendor/jsQR.js`)

jsQR 1.4.0 by Cosmo Wolfe — Apache License 2.0, see `app/shell/vendor/jsQR.LICENSE`. Used by the Android setup
page to read the pairing QR code.

## Data sources

- **arXiv** — metadata via the arXiv API, figures from arXiv HTML. Thank you to arXiv for use of its open access
  interoperability. Paper content remains © its authors and is shown under the license chosen for each paper.
- **OpenAlex** — CC0.
- **Semantic Scholar** — used under the Semantic Scholar API License Agreement when a key is configured.

## QR Code Generator for JavaScript (`web/vendor/qrcode.js`)

qrcode-generator 1.4.4 by Kazuhiko Arase — MIT License, <https://github.com/kazuhikoarase/qrcode-generator>.
"QR Code" is a registered trademark of DENSO WAVE INCORPORATED.
