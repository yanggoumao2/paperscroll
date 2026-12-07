# Changelog

PaperScroll is actively maintained; this file lists user-visible changes. Dates are UTC+8.

## 0.8.0 — 2026-12-07

- AI tools: the Codex desktop app is now found on Windows even without the npm CLI. It keeps its own copy of the
  Codex CLI inside the app package, which is not on PATH; PaperScroll now finds it through the app's package
  registration and uses it like the npm CLI (same sign-in and quota).
- AI tools: TRAE CLI (`traecli`, ByteDance) can be used, experimental; it offers Doubao, DeepSeek and other
  models. TRAE's documentation limits it to TRAE Enterprise flagship-plan customers.
- AI tools: DeepSeek, with your own API key (Settings → AI 工具 → DeepSeek API key), experimental. It explains,
  answers questions and translates like the other tools, paid from your DeepSeek balance, which settings show.
  The models are listed from DeepSeek; the default is deepseek-chat (deepseek-reasoner thinks first and costs
  more). The key is stored on your computer like the DeepL key and sent only to api.deepseek.com.
- Settings → AI 工具 explains that command-line tools are needed (with the install commands): chat apps and
  websites (ChatGPT, Gemini, Doubao) cannot be called.
- Android app 0.8.0 (versionCode 10): only the number changes.

## 0.7.0 — 2026-12-04

- New page 风向 (field trends, in the bottom bar): what your field publishes compared with what the feed shows you,
  so a direction you see a lot is not mistaken for the mainstream. It takes every paper of one arXiv category (by
  default the one most of your reading comes from; any followed category with at least 600 papers can be chosen)
  and groups it into about 8 broad and 24 fine directions. The page lists the directions you may be missing
  (large or rising, but rarely in your feed) with a sentence on each and entry papers you have not been shown,
  then the directions you see a lot, and a folded 领域全貌 with every direction's share and recent growth.
- Only directions that come out the same when the grouping is repeated with other random seeds are shown, and
  each rise or fall is checked against a plain keyword count. Computed in the background once a week, starting
  as soon as the library is loaded (about two minutes for 7,000 papers).
- The feed gets a 领域风向 card now and then (about one card in ten, at most one per batch) from directions you
  may be missing, with the reason on the card; fewer if you keep skipping them. Rising directions you already
  read a lot are not pushed.
- 译 can use the AI tool from settings instead of DeepL, for readers who cannot get a DeepL key (#3). Settings →
  翻译 has a new choice: 自动 (DeepL when a key is set, otherwise the AI tool), DeepL, or AI 工具. The AI tool is
  slower than DeepL (about half a minute to a minute per call with Codex) and uses your own account; its results
  are cached like DeepL's. A paragraph whose formulas or citations it changed is shown in the original rather
  than garbled.
- While a translation runs, 译 reads 翻译中 and pulses, and a note says the AI tool is working; translating a
  section of the full text shows its progress under the heading (3 / 18 段) and, if it stops, how far it got.
  Sections are translated in small batches, three at a time, each shown as soon as it is back.
- Translating a section of the full text now includes its bullet lists (a contribution list, say); they were
  skipped before.
- Full text: raw PDF link code that arXiv's converter prints as text (attr/Border … /URI (…) with ¡¡ ¿¿) is
  replaced by a plain link. Papers already opened are converted again.
- No more coloured bars on the left of boxes (status boxes, quotes, translations, explanations, the desktop tab
  bar); they use rounded backgrounds instead.
- Android app 0.7.0: the PaperScroll title on the start page is centred (it sat on the left).

## 0.6.2 — 2026-12-02

- First library build no longer hangs on 「正在建立论文库」 when arXiv cannot be reached (common in mainland
  China without a proxy). A failed arXiv fetch used to stop the whole sync, so bioRxiv / medRxiv / journals /
  conferences were never fetched and the page kept showing "arXiv". Now each source fails on its own: the
  others are still fetched, embedded and shown, and the failed one is fetched again later.
- A failed sync is retried automatically after 10, 20 and 40 minutes, then hourly, instead of waiting for the
  next scheduled sync or a restart.
- The feed says when the library could not be built, with the reason (cannot connect to export.arxiv.org,
  timeout, or rate-limited by arXiv), a proxy hint and the next retry time; its button now starts a new sync
  (重新同步). 设置 shows the retry time as well.
- arXiv: an unreachable server is detected in about 15 seconds instead of several minutes; the first page is
  small, so progress shows within seconds.
- The list of data sources at the bottom of the feed names all sources (bioRxiv, medRxiv, OpenAlex venues,
  Europe PMC).
- Android app 0.6.2 (same number as PaperScroll; no change in the app itself).

## 0.6.1 — 2026-12-02

- README (English and Chinese) describes the 0.6.0 features: AI explanations and questions, PDF paragraphs,
  contents and page numbers, journals and conferences, Figure 1 from PDFs, bounded storage.
- The Android app carries the same version number as PaperScroll (0.6.1).
- LICENSE: an additional permission for a contributor who helped the project (@orbit-nomad), and his GitHub
  account named correctly.
- No change to how the app works; see 0.6.0 below for what is new.

## 0.6.0 — 2026-12-02

**Full-text reader**
- PDF papers (and papers opened as PDF): a tap takes a whole paragraph to translate (译这段) or explain
  (解释这段); a long-press selection can be widened to its paragraph (解释整段). Paragraphs are found on one- and
  two-column pages. Pinch with two fingers to zoom (1–4×).
- PDF contents (目录): the PDF's bookmarks, or its headings found in the text, with page numbers.
- Page number at the bottom right: pages for PDFs, screens for the web version.
- A tap selects a sentence, a long-press selects freely; tapping a paragraph no longer translates it; selections
  stay inside their paragraph. Tables written by LaTeXML as spans are shown as tables; leftover LaTeX preamble
  arguments above the abstract are gone.

**AI tools (optional, off by default)**
- Uses an AI tool already on your computer (Codex, Claude Code, Antigravity, Gemini CLI, Ollama and others),
  with your own account, only when you tap: explain sentences, a paragraph or a formula, ask follow-up
  questions, or ask about the whole paper or one section (问 AI, or 问 beside a contents entry) without
  selecting anything.
- Answers cite the paper and are kept: explained parts get a dotted underline and reopen with their
  conversation. Markdown and formulas in answers are shown formatted.
- 设置 → AI 工具 names the tool and model in use; the answer window can switch them.
- Without any AI tool, or with AI switched off, nothing changes: the AI buttons are simply not shown.

**Sources**
- Conferences (NeurIPS, ICML, ICLR, CVPR, ICCV, ACL, EMNLP, ICRA, IROS, CoRL, …) and any journal or conference
  found by search; venues suggested by research field (OpenAlex fields and subfields). Venue papers use their
  arXiv version when there is one (figure, web full text, AI), and arXiv papers accepted at a followed venue
  join it. Journals and conferences are kept for at least a year. New field: geography and remote sensing.
- Figure 1 is cut out of PDFs for papers without an arXiv version (instead of the first page).
- Every affiliation is listed and numbered to its authors; parent institutions are merged into their part.
- Semantic Scholar data (TL;DR, citations, venue) updates again: a batch it does not know yet no longer stops
  the run.

**Storage, memory, start-up**
- Figures, full texts and AI conversations unused for 30 days are removed and capped (300 MB each); settings
  show the disk use and can clear caches. Less memory in the background (OpenBLAS threads, the embedding model
  and the PDF helper are released when idle).
- Settings save themselves.
- Slow links (a relayed Tailscale connection): no blank screen while the page loads, the offline page retries
  by itself, and a UI update is downloaded before the page reloads.

**Android app**
- The app now carries the same version number as PaperScroll (0.6.0; the previous app was 0.3.0).
- The keyboard no longer covers text fields; off home Wi-Fi the app connects through Tailscale instead of
  giving up on the LAN address; a start-up screen covers the wait for the computer.

**License**
- From this version on, PaperScroll is source-available under the PolyForm Strict License 1.0.0 instead
  of MIT. You may read the code and use the app for noncommercial purposes; changing it, building on it or
  redistributing it needs written permission. Contributors may change the code to send pull requests, and grant
  the maintainer a license to their contributions (see LICENSE and CONTRIBUTING.md). Versions up to 0.5.2 stay
  under MIT.

## 0.5.2 — 2026-11-30

- Fix (macOS): quitting PaperScroll (⌘Q, Dock → Quit, the menu bar icon's 退出) stops the background HTTP
  service and releases its port; before, it only hid the window. Closing the window keeps the service running
  so paired phones stay connected, and clicking the Dock icon brings the window back. Logging out or shutting
  down the Mac is not held up by PaperScroll. Thanks to @orbit-nomad (#1, #2).
- The hint shown after closing the window names the right place to reopen it on each system (Dock / menu bar
  on macOS, the tray on Windows and Linux).

## 0.5.1 — 2026-11-30

- Starting the app no longer shows an empty page: a start-up screen appears as soon as the page arrives and says
  what is happening; if the computer is slow it says why it may be, and after 15 s offers to reconnect. The feed
  shows its loading card at once, with the same kind of hints.
- Faster start, measured on a slow link (300 ms round trip, 1.5 Mbit/s, like a Tailscale relay): first thing on
  screen 2.3 s → 0.4 s; first paper 24.6 s → 7.9 s after an update and 13.7 s → 3.0 s on a normal start;
  814 KB → 255 KB transferred after an update, 14 KB on a normal start. How: the computer compresses pages,
  scripts and data (gzip); scripts and styles carry the UI version and are kept by the phone until the next
  update; the formula library loads only when a full text is opened; profile and first papers are asked for at
  the same time; choosing papers no longer scans every paper's categories (1.5 s per batch, up to 15 s after
  the computer starts); a batch waits at most 1.5 s for new pictures (they appear when ready).
- Figures: pinch with two fingers to zoom, drag with one finger, double tap to zoom in or back out, tap beside
  the figure to close (mouse wheel zooms on computers).

## 0.5.0 — 2026-11-30

- More sources besides arXiv: **bioRxiv** and **medRxiv** preprints by subject (official bioRxiv API), and the
  leading **journals** of each field — 98 of them, from Nature, Science, Cell, NEJM and The Lancet to TPAMI,
  Science Robotics, PRL, JACS, AER and Econometrica — from OpenAlex. Pick them in Settings → 论文库 → 选择类目与来源
  (bioRxiv / medRxiv subjects and journals grouped by field, searchable); the field presets include them. Journal
  papers whose arXiv version is already in the library are not added twice.
- Full text for them in the same reader: journal articles in PubMed Central through Europe PMC (the publisher's
  XML, with figures from the article's image package), open-access PDFs in the app, otherwise the paper's own page
  in the browser (bioRxiv / medRxiv do not let programs download their full text). Journal papers in PubMed
  Central get their first figure as the card picture.
- Titles and abstracts: TeX math is shown as readable text (15×, π₀, ℝᵈ, √n, x̂, …) instead of "15times";
  \cite, \href and similar commands are cleaned up.
- Full text: long inline formulas may break at operators, so far fewer paragraphs fall back to the browser's own
  justification; display formulas wider than the screen are set smaller (down to 65%) instead of being cut off.
- The full-text cache cleans itself: what was not opened for 60 days is removed (never for liked, saved or noted
  papers), and the cache stays under 1.5 GB.
- Cards without a picture keep their text in the middle of the page; a venue stamp keeps its own width.

## 0.4.0 — 2026-11-30

- Full text (读全文): the whole paper inside the app instead of a PDF in the browser. arXiv's HTML version
  (converted from the authors' LaTeX; about 5 in 6 papers) is rewritten on the computer into the app's own
  typography: sections with a table of contents, formulas with KaTeX (arXiv's MathML as fallback), figures that
  open full screen, scrollable tables, pseudocode, theorems, footnotes; citations and references to figures or
  equations open in a small card instead of jumping away. Tap a paragraph to translate it (formulas and
  citations stay as they are), or 译 next to a heading for the whole section; translations are cached. The
  reading position is kept per paper. Papers without an HTML version open as PDF pages inside the app (pdf.js),
  where selected text can be translated as everywhere else. Pages, images and PDFs are fetched by the computer
  and cached under `data/fulltext`, so the phone never needs to reach arXiv itself.
- The PDF button on a card opens the PDF inside the app.

## 0.3.5 — 2026-11-30

- Phones: close reading and the feed cards are justified again, without the big gaps between words. Line breaks
  are now chosen for the whole paragraph at once (as TeX does) instead of line by line, with hyphenation and a
  touch of letter spacing; at phone width the widest gap in a line is at most about twice a normal space in 95%
  of lines (before: four times).

## 0.3.4 — 2026-11-29

- Fix (crash): the desktop app could close by itself shortly after opening the feed. Papers without a figure get
  their PDF's first page rendered with PDFium, which is not thread-safe; several such cards at once crashed the
  whole app (Windows: `pdfium.dll`, 0xc0000409). Rendering now runs one at a time in a helper process, so even a
  broken PDF only loses that picture. Papers whose PDF cannot be rendered are remembered instead of being
  downloaded again on every view; the helper process exits by itself if the app is killed. (Introduced in 0.3.1.)

## 0.3.3 — 2026-11-29

- Fix: with a large library (tens of thousands of papers) the desktop app could quit at start with "server did not
  start", also right after an in-app update: loading the library took about as long as the app waited (15 s).
  The library now loads in the background (the server answers within a second, the first feed waits for it) and the
  app waits as long as the server is still starting.

## 0.3.2 — 2026-11-29

- Phones: English text is set ragged-right instead of justified (a narrow column left big, uneven gaps between
  words, most visible in close reading); tablets and computers keep the justified column. Close reading follows
  the font-size setting.

## 0.3.1 — 2026-11-29

- Desktop app has its own window (pywebview + the WebView2 component built into Windows) instead of an Edge app
  window: own taskbar icon, storage separate from the browser, closing the window keeps PaperScroll in the tray,
  starting it again brings the window back, exports open a Save dialog.
- Wide-screen layout (≥ 1024 px: desktop app, browser on a computer): sidebar instead of the bottom tab bar, each
  paper as a spread (headline across; figure with the rest of the abstract | problem / method / result, authors and
  links; very wide figures span the spread), actions on the right edge, reading drawer from the right, settings in
  two columns, keyboard shortcuts (↑/↓, L, S, N, Enter, P, X, R). Phones keep the old layout.
- Category picker: all 155 arXiv categories by field with Chinese and English names, searchable; chips show the
  Chinese name (`web/categories.js`).
- Not only for computer science: the first-run page asks for the research field (16 presets from AI to physics,
  biology, economics, earth science; multi-select) and syncs that field's arXiv categories; example topics follow
  the field. A fresh install waits for this choice before its first sync. The picker can add a whole field in one
  click and jump to any discipline. Fields that publish mostly outside arXiv (biology, chemistry, neuroscience) are
  flagged.
- Papers from categories you no longer follow are not recommended any more (they used to stay in the feed until
  they aged out); liked / saved / annotated ones are kept. Categories added during a sync are fetched right after it.
- Every card fills the page and has a picture: landscape figures span the spread and get the room the text
  does not need, the rest of the abstract goes under the figure or into the text column (whichever has room),
  short paragraphs spread over the column; papers without a usable figure show the first page of their PDF
  (pypdfium2, marked 论文首页).
- Reading options all do something: 详读 lets the figure give way so the text is complete (it was identical to
  标准), 精简 gives the figure more room, the font size is no longer undone by the page filling.
- Recommender: dwell time is no longer used (a screen left on while you are away looked like interest); quick
  swipes still count slightly against a paper. Settings → 重置推荐系统 forgets the learned history (likes, saves,
  notes stay).
- Topic suggestions from your categories (first run and Settings → 我的课题); an empty topic is written from the
  categories. Category picker: 全选 / 清空 per field and 全部清空.
- Settings show which API keys are saved (last 4 characters), today's OpenAlex usage and what OpenAlex reports;
  "检查 OpenAlex key 和额度" tests a key before saving.
- Desktop app updates itself: tray menu or Settings → 关于与更新 downloads the new installer from GitHub,
  checks size and SHA-256, installs silently and reopens; the library is kept.
- Away from home: Settings → 手机连接 → 在外面也能用 walks through Tailscale (install, sign in, forward, phone
  app, rescan) with buttons in the desktop window; a forwarding left over from an old PaperScroll is taken over.
- The pairing QR code used the address of a proxy's TUN adapter (Clash/Mihomo 198.18.x.x) or of a VM adapter
  that phones cannot reach; it now lists the real Wi-Fi / Ethernet addresses (Wi-Fi first, up to 3).
- Large screens get larger type (up to +7 px on 1920 px, on top of the font-size setting).
- Linux (x86_64, Qt WebEngine, tar.gz with install.sh) and macOS (Apple silicon, .app) packages, built and
  start-tested by GitHub Actions (`.github/workflows/desktop.yml`, `desktop/build.sh`). Without a tray (e.g. plain
  GNOME) closing the window quits instead of hiding.
- Checked on iPhone SE / Pro Max, small and large Android, iPad portrait / landscape, 1280 and 1920 px windows
  (`server/dev/device_matrix.py`).
- Settings → 手机连接 was hidden in the desktop app's window (it counted as an installed web app); it now shows on
  every computer and only hides on phones and tablets.

## 0.3.0 — 2026-11-28

- **Windows desktop app** (0.3.0, `desktop/`): one installer (`PaperScroll-Setup-<version>.exe`, per-user, no
  Python or admin rights) that runs the server in the background with a tray icon, opens the interface in its own
  window, starts at login, checks GitHub for new versions and keeps data in `%APPDATA%\PaperScroll`. Built with
  PyInstaller + Inno Setup (`desktop/build-windows.ps1`). Guide `docs/desktop.md`.
- **Pairing instead of open access**: every request needs an access token (`server/paperscroll/auth.py`). Devices
  pair by scanning the QR code in Settings → 手机连接 (`/pair` page: opens the Android app, or pairs Safari and keeps
  the token for Add to Home Screen) or with a 6-digit code (10 min, single use, 5 attempts). Settings can unpair all
  devices. `run.py --url` prints the link for the computer itself. **Existing browsers and phones must pair once.**
- The server now listens on the local network by default (new configs: `"host": "0.0.0.0"`), announces itself via
  mDNS (`_paperscroll._tcp`, new dependency `zeroconf`), and the desktop app sets up `tailscale serve` on 8766 when
  Tailscale is signed in (only if 8766 is not already forwarded elsewhere).
- Android app 0.3.0: setup page scans the QR code (jsQR), lists computers on the same Wi-Fi and pairs with the
  6-digit code, or takes an address; remembers all of the computer's addresses and uses the first that answers;
  `paperscroll://pair` deep link from the browser.
- Model download falls back to hf-mirror.com when huggingface.co is unreachable.

- One Android APK for everybody (0.2.0): nothing is built in; first launch shows a setup page that tests and
  remembers the address of your own server (`ServerConfigPlugin`, `paperscroll://set|reset|retry`), Settings →
  更换电脑 switches it, the offline page can change it too. Release signing via `PAPERSCROLL_KEYSTORE`.
- Settings → 手机连接 (desktop browser): the addresses this computer can be reached at (Tailscale, LAN) with a QR code.
- iPhone / iPad: Home Screen web app (apple-touch-icon, full-screen meta, safe areas), centred reading column on
  tablets and desktop browsers, clipboard fallback over plain HTTP. New guide `docs/ios.md`.

- On-demand translation through DeepL (free key is enough, set in Settings → 翻译): 译 on a card translates the
  title and the problem/method/result lines, 译 in close reading translates the abstract sentence by sentence
  (colours kept), and selecting any text offers to translate only the selection. Nothing is translated
  automatically; results are cached per language. 17 target languages.

- Recommender v2 (`server/paperscroll/recsys.py`): dwell time relative to your usual pace, figure / close-reading /
  link / share signals, multiple interests (weighted spherical k-means, item-to-item recall), recall channels for
  topic, session, liked authors and exploration, Thompson-sampling allocation between channels, online-learned
  weights for recency / citations / venue / keywords, near-duplicate filtering. `"recommender": "v1"` in
  `data/config.json` switches back. Settings page shows the learned interests.
- Events carry a client id; resent events are stored once (older versions could record the same view twice).
- `server/dev/rec_eval.py`: offline replay of your own history (read vs skipped, ROC-AUC, v1 vs v2).

- Contribution guide in English and Chinese (fork → pull request, how to get credited), pull request template,
  contributors gallery in the README.

## 0.1.0 — 2026-11-27

First public release.

- Swipeable one-paper-per-screen feed with pull-to-refresh, double-tap to like, reading counter.
- *At a glance*: problem / method / result sentences picked from the abstract by rules (no LLM), numbers highlighted,
  method name and paper type, code and project links, page/figure counts.
- Key figure from arXiv HTML, full-width with top crop for tall figures, full-screen viewer.
- Venue stamp with CCF and CORE levels; citations and published venue from OpenAlex; optional Semantic Scholar TL;DR.
- Ranking: multilingual MiniLM embeddings + BM25 + recency + quality, Rocchio feedback from likes/saves/notes/hides,
  four preference knobs, adjacent-field exploration cards, *why recommended* line.
- Library with notes; export to BibTeX, Markdown, CSV, JSON.
- Daily incremental arXiv sync of configurable categories with a rolling window.
- Paper and night themes, adjustable font size, justified text with TeX-pattern hyphenation.
- Android shell (Capacitor 7) that loads the UI from the server (UI updates without reinstalling), native splash,
  haptics, share sheet, offline page; ignores the system font scale.
- Windows scheduled-task installer, systemd unit, launchd example.
