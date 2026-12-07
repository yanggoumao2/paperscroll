<p align="center">
  <img src="docs/images/logo.png" width="96" alt="PaperScroll logo">
</p>

<h1 align="center">PaperScroll</h1>

<p align="center">
  <b>Scroll arXiv like short videos — a private, self-hosted paper feed for your phone.</b><br>
  One paper per screen · the problem, method and result at a glance · recommendations that learn from you.
</p>

<p align="center">
  Inspired by <a href="https://paperdance.org">PaperDance</a> · <a href="README.zh-CN.md">中文说明</a> ·
  <a href="docs/desktop.md">Desktop app</a> ·
  <a href="docs/server.md">Server setup</a> ·
  <a href="docs/android.md">Android app</a> ·
  <a href="docs/ios.md">iPhone / iPad</a> ·
  <a href="docs/how-it-works.md">How it works</a> ·
  <a href="docs/faq.md">FAQ</a>
</p>

https://github.com/user-attachments/assets/83b980bd-9705-48e1-a686-40216ee145d5

<p align="center"><sub>▶ One-minute introduction (English voice-over, Chinese subtitles)</sub></p>

<p align="center">
  <img src="docs/images/feed.jpg" width="820" alt="Three PaperScroll cards on a phone">
</p>

> **Status: actively maintained.** New features and fixes land regularly; see [CHANGELOG.md](CHANGELOG.md).
> Questions, bugs or ideas: open an issue or write to **kyyang26@m.fudan.edu.cn**.

---

## Why

PaperScroll is **inspired by [PaperDance](https://paperdance.org)** (纸上跳舞), which showed how pleasant it is to
browse new papers as a swipeable feed. We built PaperScroll as a source-available, self-hosted take on that idea:
it runs entirely on your own computer (desktop app for Windows, Linux and macOS), comes with an Android app and an iPhone/iPad home-screen app, and adds a few things of its own
(problem / method / result at a glance, venue levels, local recommendations that learn from you).


Keeping up with arXiv means skimming hundreds of new titles a day. PaperScroll turns that into a feed you
can swipe through on the bus: every card shows the key figure and the three sentences of the abstract that
state the **problem**, the **method** and the **result**, so you can decide in a few seconds whether a paper
deserves a closer read. Your likes, saves and skips quietly steer what comes next.

Everything runs on a computer you own. There is no account, no cloud service and no LLM bill: papers come
straight from arXiv, embeddings are computed locally on the CPU, and the phone talks to your computer over
your Wi-Fi at home and over [Tailscale](https://tailscale.com) (a private network between your own devices) elsewhere.

## Features

**Reading**
- One paper per screen; swipe (or mouse wheel / ↑↓ on a computer); pull down or tap ↻ for a fresh batch.
- *At a glance*: the problem / method / result sentences picked out of the abstract (verbatim, never invented),
  with numbers such as `+12.3%` or `2.5×` highlighted.
- Every paper has a picture: the key figure from the official arXiv HTML version, or Figure 1 cut out of the PDF
  (the first page only when that fails); tap for a full-screen view, pinch to zoom.
- Method name and paper type (benchmark, dataset, survey, real-robot, theory) as a kicker above the title.
- Venue stamp with its level, e.g. **CVPR 2026 · CCF-A · CORE A\***, from the CCF list and the CORE ranking
  (computer science only).
- Citation counts and published venues from [OpenAlex](https://openalex.org) (optionally Semantic Scholar).
- Links to code and project pages found in the abstract; page and figure counts from the arXiv comment.
- *Close reading*: the full abstract with each sentence coloured by its role, plus PDF / HTML / arXiv links.
- *Sources*: arXiv, bioRxiv / medRxiv preprints by subject, leading journals and conferences (NeurIPS, ICML, ICLR,
  CVPR, ACL, ICRA, IROS, CoRL, …) and any other journal or conference you search for (via OpenAlex), with venues
  suggested for your research field. A venue paper uses its arXiv version when there is one (figure, full text,
  AI), and arXiv papers accepted at a venue you follow join it.
- *Full text* (读全文): the whole paper inside the app, set like the rest of it: sections with a table of contents,
  formulas (KaTeX), figures and tables, citations and footnotes that open in place. A tap selects a sentence,
  a long-press selects words; 译 translates the selection or a whole section. Built from arXiv's HTML version of
  the LaTeX source; other papers open as PDF pages in the app, where a tap takes a whole paragraph (translate or
  explain it), with contents from the PDF, a page number and pinch to zoom.
- On-demand translation with DeepL (free key) or the AI tool set up in settings: a whole card, the close reading, or just the selected text.
- Paper and night themes, font size, and three densities: 精简 (method only, larger figure), 标准, 详读 (text
  complete, every author).
- On a computer each paper is a two-column spread that fills the screen; phones and tablets in portrait get cards.
- The interface is in Simplified Chinese (papers stay in English); an English UI is on the roadmap.

**AI explanations (optional, off by default)**
- Uses an AI tool already on your computer — Codex, Claude Code, Antigravity, Gemini CLI, Ollama, LM Studio and
  others — with your own account, and only when you tap. Settings show which tool and model are used; the answer
  window can switch them.
- Only command-line tools and local model servers can be called; chat apps and websites (ChatGPT, Gemini, Doubao)
  cannot. The Codex desktop app counts: its built-in CLI is found on Windows.
- DeepSeek can be used with your own API key (Settings → AI 工具), paid from your DeepSeek balance; the key stays
  on your computer and is sent only to DeepSeek. TRAE CLI (TRAE Enterprise flagship plan only) offers Doubao and
  DeepSeek models too.
- Explain a sentence, a paragraph or a formula, then ask follow-up questions; or ask about the whole paper or one
  section (问 AI, or 问 beside an entry of the contents) without selecting anything.
- Answers cite the paper and are kept on your computer: explained parts are underlined and reopen with their
  conversation; formulas and lists in answers are formatted.
- Without an AI tool, or with AI switched off, nothing changes — the AI buttons are simply not shown.

**Recommending**
- First run: pick your field (16 presets — AI, robotics, mathematics, physics, statistics, biology, economics, …),
  then tap suggested topics, write one English sentence, or leave it empty.
- Ranking by semantic similarity (multilingual MiniLM embeddings), keyword match (SQLite FTS5 / BM25),
  freshness and venue quality.
- Learns from likes, saves, notes, opening figures, close reading and links (more like these) and from
  "not interested" and instant swipes (fewer). **Dwell time is not used** — a screen left on while you are away is
  not interest. Several interests are tracked separately. Settings → 重置推荐系统 starts over.
- Four knobs: recency, topical strictness, quality (accepted / highly cited) and novelty; occasional
  *adjacent-field* cards keep you out of a bubble.
- Every card says why it was picked ("top 1% match · mentions *diffusion policy*").
- *Field trends* (风向): your field's directions with their share of the field next to their share of your feed,
  and which ones are rising, so a direction you happen to see a lot is not mistaken for the mainstream. Blind
  spots and rising directions get entry papers, and an occasional 领域风向 card in the feed.

**Keeping**
- Library of liked / saved / noted / hidden papers with margin notes.
- Export to BibTeX, Markdown, CSV or JSON.
- Daily sync of the arXiv categories you choose (all 155, listed with Chinese and English names, select / clear by
  field), keeping a rolling window (90 days by default, journals and conferences at least a year; liked, saved
  and noted papers are never pruned).
- Bounded storage: figures, full texts and AI conversations unused for 30 days are removed (300 MB cap each);
  Settings show the disk use and can clear caches.

**Running**
- Desktop app for Windows, Linux and macOS: no Python needed, its own window, tray icon, starts at login,
  updates itself in place (the library is kept).
- Phones: Android app (pair by QR code); iPhone / iPad via Safari → *Add to Home Screen*, no App Store needed.
  Both load the interface from your computer, so UI updates need no reinstall.
- Same Wi-Fi: just works. Away from home: Tailscale, set up step by step in Settings. Only paired devices get in.
- About 0.6 GB for ~50k papers, near-zero CPU when idle.

<p align="center">
  <img src="docs/images/desktop.png" width="820" alt="PaperScroll on a computer: figure and the rest of the abstract on the left, problem / method / result on the right">
</p>

## Architecture

```
 ┌───────────── your computer ─────────────┐          ┌──── your phone ────┐
 │ arXiv API ──► ingest ──► SQLite + FTS5   │          │                    │
 │ arXiv HTML ─► key figure, affiliations   │  private │  PaperScroll APK   │
 │ OpenAlex ───► citations, venue           │◄────────►│  (Capacitor shell) │
 │ fastembed ──► local embeddings (CPU)     │ network  │   or any browser   │
 │ FastAPI ────► /api/feed, /api/... + web/ │ Tailscale│                    │
 └──────────────────────────────────────────┘          └────────────────────┘
```

| Path | What |
|---|---|
| `server/` | Python backend: ingest, enrichment, ranking, HTTP API ([details](docs/how-it-works.md)) |
| `web/` | The interface — plain HTML/CSS/JS, no build step, served by the backend |
| `desktop/` | Desktop app (tray, own window, updates), PyInstaller spec, Windows installer, Linux / macOS build |
| `app/` | Android shell (Capacitor 7) and build scripts |
| data folder | Database, figure cache, model, `config.json`, logs: `%APPDATA%\PaperScroll`, `~/Library/Application Support/PaperScroll`, `~/.local/share/paperscroll` (desktop app) or `data/` (running `server/run.py`) |
| `docs/` | Guides |

## Quick start

### 1. Computer: install PaperScroll

Download the package for your system from [Releases](https://github.com/yanggoumao2/paperscroll/releases/latest):

| System | File | Install |
|---|---|---|
| Windows 10 / 11 | `PaperScroll-Setup-<version>.exe` | Run it; no administrator rights. SmartScreen may warn (the installer is not code-signed): *More info → Run anyway*. When Windows asks whether PaperScroll may use the network, click **Allow** |
| Linux (x86_64) | `PaperScroll-<version>-linux-x86_64.tar.gz` | Unpack and run `./install.sh` (installs for your user, adds a menu entry) |
| macOS (Apple silicon) | `PaperScroll-<version>-macos.zip` | Unzip, drag PaperScroll to Applications; the first time right-click → *Open* (not notarised) |

> Linux and macOS packages are available from v0.3.1 on, built and start-tested by GitHub Actions; the macOS window
> and tray have not been tried on a real Mac yet — please report problems.

Pick your field and topic, and PaperScroll downloads papers and the embedding model (~120 MB) in the background
(the first library takes 10–30 minutes; you can use it meanwhile). It then stays in the tray, starts at login and
syncs daily. Closing the window keeps PaperScroll running on macOS, Windows, and Linux desktops with a tray.
On macOS, use ⌘Q or choose Quit from the Dock or menu bar icon to stop the background service.

### 2. Phone: scan to pair

On the computer: tray icon → *连接手机…* (or *Settings → 手机连接*) shows a QR code and a 6-digit code.

**Android**
1. Scan the QR code with the camera or a browser.
2. Without the app, the page offers the APK (Android 6.0+); install it, come back and tap *用 App 打开*.
3. Or open the app and scan from there, or pick your computer under *同一个 Wi-Fi 下的电脑* and type the code.

**iPhone / iPad** (no App Store version; *Add to Home Screen* gives the same full-screen app)
1. Scan the QR code with the Camera app and open the link in **Safari** (from WeChat: *Open in Safari* first).
2. Tap *开始使用* — the device is paired.
3. Safari → *Share* → *Add to Home Screen* → *Add*; from now on open PaperScroll from its icon.

Details: [docs/android.md](docs/android.md), [docs/ios.md](docs/ios.md).

### 3. Away from home (optional)

Not needed on the same Wi-Fi. To read in the lab or on the train, open *Settings → 手机连接 → 在外面也能用* on the
computer and follow the buttons: install [Tailscale](https://tailscale.com) → sign in → turn on access; install
Tailscale on the phone too (App Store / Google Play / official APK), sign in with the same account and scan the
QR code again. The phone then uses whichever address answers. Tailscale is free, encrypts the traffic between your
own devices and needs no public IP. Details: [docs/desktop.md](docs/desktop.md).

### 4. Updates

Tray menu or *Settings → 关于与更新*: the Windows app downloads, verifies and installs the new version and reopens;
the library, likes, notes and settings are kept, nothing is rebuilt. Phones get the new interface automatically.

<details>
<summary>Run from source (developers, macOS, Linux)</summary>

You need Python 3.11–3.12 and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/yanggoumao2/paperscroll.git
cd paperscroll/server
uv sync                      # creates server/.venv with the dependencies
uv run python run.py         # prints the address with your access token: http://127.0.0.1:8765/?t=…
```

Open the printed address. Background service: [docs/server.md](docs/server.md#run-it-in-the-background).
Tray app from source: `python desktop/paperscroll_desktop.py` ([docs/desktop.md](docs/desktop.md)).
Phones: [docs/android.md](docs/android.md), [docs/ios.md](docs/ios.md).
</details>

If huggingface.co is unreachable (e.g. mainland China), the model is downloaded from hf-mirror.com automatically.

## Configuration

Most settings live in the app (*Settings*): research topic and keywords, the four ranking knobs, theme,
font size, density, arXiv categories, retention window, API keys (shown by their last 4 characters once saved,
with today's OpenAlex usage) and resetting the recommender. They are stored in `data/config.json` and the
database. See [docs/configuration.md](docs/configuration.md) for every option, including environment variables.

Optional free API keys make enrichment faster:
- **OpenAlex** (citations, venues) — <https://openalex.org/settings/api>. Without a key PaperScroll uses
  the small anonymous daily budget and backfills over a few days.
- **Semantic Scholar** (TL;DR summaries) — <https://www.semanticscholar.org/product/api>.

## Privacy and security

- Your topic, interactions and notes never leave your computer. Outgoing requests go only to arXiv,
  OpenAlex and (if configured) Semantic Scholar, and contain paper identifiers only.
- Only devices **paired** with the computer can use it (QR code, or a 6-digit code valid for 10 minutes and
  5 attempts). The server listens on the local network so phones on the same Wi-Fi can connect; never forward the
  port to the internet — use Tailscale away from home. See [docs/server.md](docs/server.md#security).

## Roadmap

- [ ] English interface (i18n)
- [x] PDF first page for papers without a usable figure
- [x] Optional AI explanations and questions with your own AI tools (Codex, Claude Code, Ollama, …)
- [ ] Optional on-device or local-LLM one-line summaries
- [x] Release-signed APK in GitHub Releases; iPhone/iPad as a Home Screen web app
- [x] Windows desktop installer with QR pairing for phones
- [x] macOS / Linux packages (CI builds)
- [x] Step-by-step Tailscale set-up, in-app updates
- [x] Journal and conference papers (OpenAlex)
- [ ] OpenReview
- [ ] Native iOS shell (needs a Mac and an Apple developer account — contributions welcome)
- [x] bioRxiv / medRxiv; following any journal or conference
- [ ] More preprint servers; following authors

Suggestions are welcome — open an issue, or pick an item and send a pull request.

## Contributing

PaperScroll is open to everyone: bug fixes, better designs, new paper sources, docs.
Have a better approach? Open an issue to discuss it, then fork the repository and send a pull request —
every merged pull request makes you a contributor. See [CONTRIBUTING.md](CONTRIBUTING.md) for the workflow,
how to make sure you are credited, and the terms for contributions. For anything else, contact **Kunyu Yang** at **kyyang26@m.fudan.edu.cn**.

<a href="https://github.com/yanggoumao2/paperscroll/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=yanggoumao2/paperscroll" alt="Contributors">
</a>

## Acknowledgements

Inspired by [PaperDance](https://paperdance.org); PaperScroll is an independent project and not affiliated with it.
Data from [arXiv](https://arxiv.org) (thank you to arXiv for use of its open access interoperability),
[OpenAlex](https://openalex.org) and [Semantic Scholar](https://www.semanticscholar.org).
Venue levels from the [CCF recommended list](https://www.ccf.org.cn/) via
[CCFrank4dblp](https://github.com/WenyanLiu/CCFrank4dblp) and the [CORE rankings](https://portal.core.edu.au/conf-ranks/).
Third-party components are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

© 2026 Kunyu Yang. **Source-available, not open source**: from version 0.6.0 on, PaperScroll is licensed under the
[PolyForm Strict License 1.0.0](LICENSE). You may read the code and use the app for noncommercial purposes; you
may not change it, build on it or redistribute it without written permission. Contributors may change the code to
send pull requests (see [LICENSE](LICENSE) and [CONTRIBUTING.md](CONTRIBUTING.md)). Versions up to 0.5.2 were
released under the MIT License and stay so. For other uses, write to kyyang26@m.fudan.edu.cn.

Paper metadata, abstracts and figures belong to their authors and are shown under arXiv's terms; PaperScroll only
caches them locally for personal reading.
