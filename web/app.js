/* PaperScroll front end: one file, no build step. Runs in a browser (served by the PC) or inside the Android APK. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const Cap = window.Capacitor;
  const native = !!(Cap && Cap.isNativePlatform && Cap.isNativePlatform());
  const plug = (n) => (Cap && Cap.Plugins && Cap.Plugins[n]) || null;
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  // opened from the home screen (iPhone/iPad "Add to Home Screen", Android PWA install)
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;

  // ---------------------------------------------------------------- storage helpers
  const ls = {
    get(k, d) { try { const v = localStorage.getItem("ps." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem("ps." + k, JSON.stringify(v)); } catch { /* storage unavailable */ } },
  };
  const DEFAULT_SERVER = "http://127.0.0.1:8765";   // only used by an APK that bundles the UI; normal builds load it from the server
  const bundled = location.hostname === "localhost";   // old APKs ship the UI inside; new ones load it from the PC
  // the generic Android app (any user's server, saved on the phone) marks its WebView; it is switched with paperscroll:// links
  const shell2 = /PaperScrollShell\/2/.test(navigator.userAgent);
  // a phone or tablet (the pairing QR code only makes sense on the computer itself)
  const phone = /Android|iPhone|iPad|iPod|Mobile/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
  // wide screens (desktop app, browser on a computer): sidebar + two-column paper spread
  const wideMQ = matchMedia("(min-width: 1024px)");
  const server = () => (native && bundled ? ls.get("server", DEFAULT_SERVER) : "").replace(/\/$/, "");
  const abs = (p) => (p && p.startsWith("/") ? server() + p : p);

  async function api(path, opts = {}) {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), opts.timeout || 25000);
    try {
      const r = await fetch(server() + path, {
        method: opts.method || "GET",
        headers: opts.body ? { "Content-Type": "application/json" } : {},
        body: opts.body ? JSON.stringify(opts.body) : undefined,
        signal: ctl.signal,
      });
      if (!r.ok) {
        if (r.status === 401) showUnpaired();
        let d = ""; try { d = (await r.json()).detail || ""; } catch { /* not JSON */ }
        throw new Error(d || `HTTP ${r.status}`);
      }
      return opts.raw ? r : r.json();
    } finally { clearTimeout(t); }
  }

  // the computer's pairing was reset (or this is another computer): only re-pairing helps
  function showUnpaired() {
    if (showUnpaired.done) return; showUnpaired.done = true;
    location.replace("/locked.html");
  }

  function toast(msg, ms = 1800) {
    const el = $("#toast");
    el.textContent = msg; el.classList.remove("hidden");
    el.style.animation = "none"; void el.offsetWidth; el.style.animation = "";
    clearTimeout(toast._t); toast._t = setTimeout(() => el.classList.add("hidden"), ms);
  }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function haptic(kind = "LIGHT") {
    try { if (plug("Haptics")) plug("Haptics").impact({ style: kind }); else navigator.vibrate?.(12); } catch { /* no haptics */ }
  }

  // ---------------------------------------------------------------- theme + reading settings
  const reading = { density: ls.get("density", "std"), font: ls.get("font", 16), theme: ls.get("theme", "auto") };
  // Android WebView multiplies text by the system font scale (Huawei "large text"), which the card layout
  // cannot absorb. New APKs switch that off natively; for older ones, measure it and zoom the page back.
  (function undoTextZoom() {
    try {
      const p = document.createElement("span");
      p.style.cssText = "position:absolute;left:-999px;top:0;visibility:hidden;display:inline-block;font:100px/1 serif";
      p.textContent = "X"; document.body.appendChild(p);
      const z = p.getBoundingClientRect().height / 100; p.remove();
      if (z > 1.04 && z < 3) document.documentElement.style.zoom = (1 / z).toFixed(4);
    } catch { /* optional */ }
  })();
  function applyReading() {
    const root = document.documentElement;
    root.style.setProperty("--fs", reading.font + "px");
    root.dataset.density = reading.density;
    if (reading.theme === "auto") root.removeAttribute("data-theme"); else root.dataset.theme = reading.theme;
    const night = reading.theme === "night" || (reading.theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    try {
      plug("StatusBar")?.setStyle({ style: night ? "DARK" : "LIGHT" });
      plug("StatusBar")?.setBackgroundColor({ color: night ? "#15130F" : "#F3EEE4" });
    } catch { /* optional */ }
    $$("#s-density button").forEach((b) => b.classList.toggle("on", b.dataset.v === reading.density));
    $$("#s-theme button").forEach((b) => b.classList.toggle("on", b.dataset.v === reading.theme));
    $("#s-font").value = reading.font;
    $("#s-font-v").textContent = reading.font + "px";
  }

  // ---------------------------------------------------------------- prefs UI
  const PREFS = [
    ["recency", "时间 · RECENCY", [["newest", "只看最新"], ["fresh", "偏新"], ["any", "不在乎新旧"]]],
    ["fit", "主题贴合 · FIT", [["strict", "严格"], ["balanced", "适中"], ["broad", "发散"]]],
    ["quality", "论文成色 · QUALITY", [["all", "都看"], ["accepted", "优先中稿"], ["cited", "优先高引"], ["classic", "经典回顾"]]],
    ["novelty", "新鲜感 · NOVELTY", [["stable", "稳定"], ["balanced", "适中"], ["surprise", "多点惊喜"]]],
  ];
  function renderPrefs(host, prefs) {
    host.innerHTML = PREFS.map(([k, name, opts]) => `
      <div class="pref"><span class="name">${name}</span>
        <div class="seg" data-pref="${k}">${opts.map(([v, l]) => `<button data-v="${v}" class="${prefs[k] === v ? "on" : ""}">${l}</button>`).join("")}</div>
      </div>`).join("");
    $$(".seg", host).forEach((seg) => seg.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      $$("button", seg).forEach((x) => x.classList.toggle("on", x === b));
    }));
  }
  const readPrefs = (host) => Object.fromEntries($$(".seg[data-pref]", host).map((s) => [s.dataset.pref, ($("button.on", s) || {}).dataset?.v]));

  // ---------------------------------------------------------------- icons (stroked line set, drawn for this app)
  const IC = {
    like: '<svg viewBox="0 0 24 24"><path d="M12 20.3s-7.6-4.6-9.4-9.3C1.4 7.7 3.5 4.5 6.9 4.5c2.1 0 3.6 1.2 5.1 3 1.5-1.8 3-3 5.1-3 3.4 0 5.5 3.2 4.3 6.5-1.8 4.7-9.4 9.3-9.4 9.3z"/></svg>',
    save: '<svg viewBox="0 0 24 24"><path d="M6.5 3.5h11v17l-5.5-4-5.5 4z"/></svg>',
    note: '<svg viewBox="0 0 24 24"><path d="M15.5 4.5l4 4L9 19H5v-4z"/><path d="M13 7l4 4"/></svg>',
    hide: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M6 18L18 6"/></svg>',
    share: '<svg viewBox="0 0 24 24"><path d="M12 15V3.5M7.5 8L12 3.5 16.5 8"/><path d="M5 12.5V20h14v-7.5"/></svg>',
    read: '<svg viewBox="0 0 24 24"><path d="M3 5.5c3-1 6-.8 9 1 3-1.8 6-2 9-1V19c-3-1-6-.8-9 1-3-1.8-6-2-9-1z"/><path d="M12 6.5V20"/></svg>',
    pdf: '<svg viewBox="0 0 24 24"><path d="M6 3h8.5L19 7.5V21H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/></svg>',
    heart: '<svg viewBox="0 0 24 24"><path d="M12 21s-8.2-5-10.1-10.1C.6 7.3 2.9 3.8 6.6 3.8c2.3 0 3.9 1.3 5.4 3.2 1.5-1.9 3.1-3.2 5.4-3.2 3.7 0 6 3.5 4.7 7.1C20.2 16 12 21 12 21z"/></svg>',
  };

  // ---------------------------------------------------------------- today's reading counter
  const today = () => new Date().toISOString().slice(0, 10);
  const counter = ls.get("readcount", { d: today(), ids: [] });
  function renderCount(bump) {
    if (counter.d !== today()) { counter.d = today(); counter.ids = []; }
    const el = $("#read-count");
    $("b", el).textContent = counter.ids.length;
    if (bump && !reduceMotion) { el.classList.remove("bump"); void el.offsetWidth; el.classList.add("bump"); }
  }
  function countRead(id) {
    if (counter.d !== today()) { counter.d = today(); counter.ids = []; }
    if (counter.ids.includes(id)) return;
    counter.ids.push(id); ls.set("readcount", counter); renderCount(true);
  }

  // ---------------------------------------------------------------- feed
  const feedEl = $("#feed");
  const state = { cards: [], loading: false, offline: false, current: null, enterTs: 0, pin: null, serial: ls.get("serial", 0) };

  // numbers and SOTA claims are what the eye should land on
  // Soft hyphens from TeX patterns: justified English then breaks inside long words instead of
  // stretching the spaces (the phone's WebView cannot hyphenate on its own).
  let hyph = (s) => s;
  try { if (window.createHyphenator && window.hyphenationPatternsEnUs) hyph = window.createHyphenator(window.hyphenationPatternsEnUs, { hyphenChar: "\u00AD", minWordLength: 6 }); } catch { /* optional */ }
  const hi = (s) => esc(hyph(s || "")).replace(/(?:(?:&gt;|[+~≈])?\d+(?:\.\d+)?\s?(?:%|×|x\b|-fold|\s?pp\b|\s?(?:percentage )?points\b))|\bstate-of-the-art\b|\bSOTA\b/gi, (m) => `<b class="num">${m}</b>`);
  const pct = (t) => (t < 1 ? "&lt;1%" : Math.round(t) + "%");
  function whyHTML(c) {
    const w = c.why || {}, bits = [];
    if (w.reason === "trend") return `<span class="w-ex">领域风向</span>${w.kind === "rising" ? "正在升温" : "你很少刷到"}的方向 <i>${esc(w.label || "")}</i>`;
    if (c.explore) return `<span class="w-ex">邻近领域</span>与你常看的方向相关`;
    if (w.reason === "interest" && w.label) bits.push(`你常看 <i>${esc(w.label)}</i>`);
    else if (w.reason === "session") bits.push(w.label ? `接着刚才的 <i>${esc(w.label)}</i>` : "接着你刚才在看的");
    else if (w.reason === "author" && w.label) bits.push(`你喜欢过 <i>${esc(w.label)}</i> 的论文`);
    if (w.top != null && !bits.length) bits.push(`相关度 前 ${pct(w.top)}`);
    if (w.hits && w.hits.length) bits.push(`提到 ${w.hits.map((h) => `<i>${esc(h)}</i>`).join("、")}`);
    return bits.length ? `<span class="w-lb">为何推荐</span>${bits.join(" · ")}` : "";
  }
  function tierText(c) {
    const t = c.tier || {}, b = [];
    if (t.ccf) b.push("CCF-" + esc(t.ccf));
    if (t.core) b.push("CORE " + esc(t.core));
    return b.join(" · ");
  }
  function factsHTML(c) {
    const g = c.glance || {}, f = [];
    for (const u of g.code || []) f.push(`<button class="fact link" data-u="${esc(u)}">代码 ↗</button>`);
    for (const u of g.project || []) f.push(`<button class="fact link" data-u="${esc(u)}">项目页 ↗</button>`);
    if (g.code_soon) f.push(`<span class="fact">代码待公开</span>`);
    if (g.pages) f.push(`<span class="fact">${g.pages} 页${g.figures ? ` · ${g.figures} 图` : ""}</span>`);
    if (c.citations) f.push(`<span class="fact">${c.citations} 引用</span>`);
    return f.join("");
  }

  // every author, numbered to their institutions as on the paper itself (when the source says who is where)
  function authorsAll(c) {
    const affs = c.affiliations || [], map = c.author_aff || [];
    const num = map.length && affs.length > 1;
    const names = c.authors.map((a, i) => esc(a) + (num && (map[i] || []).length ? `<sup>${map[i].join(",")}</sup>` : "")).join(", ");
    const list = affs.map((a, i) => `<li>${num ? `<sup>${i + 1}</sup>` : ""}${esc(a)}</li>`).join("");
    return `<p class="authors-all">${names}</p>${list ? `<ul class="affs-all">${list}</ul>` : ""}`;
  }

  function cardHTML(c, idx) {
    const d = reading.density;
    const g = c.glance || {};
    const authors = d === "full" && c.authors.length > 2   // 详读: every author
      ? c.authors.map(esc).join(", ") + (c.n_authors > c.authors.length ? ` <i>等 ${c.n_authors} 人</i>` : "")
      : c.n_authors > 2
      ? `${esc(c.first_author)} <i>…</i> ${esc(c.last_author)} <i>· ${c.n_authors} 人</i>`
      : c.authors.map(esc).join(" <i>&amp;</i> ");
    const venue = c.venue || (c.accepted ? "Accepted" : "");
    const tier = tierText(c);
    const seal = venue ? `<div class="seal${c.fig ? "" : " inline"}">${esc(venue)}${tier ? `<small>${tier}</small>` : ""}</div>` : "";
    const pageTag = c.fig_page ? `<span class="page-tag">论文首页</span>` : "";
    let i = 0;
    const r = () => `data-r style="--i:${i++}"`;
    const plate = c.fig ? `
      <figure class="plate loading${c.fig_page ? " page" : ""}" ${r()}>
        ${seal}${pageTag}
        <div class="plate-frame" data-act="zoom"><img alt="Key figure" decoding="async" src="${esc(abs(c.fig))}"
          onload="this.classList.add('ok');this.closest('.plate').classList.remove('loading');window.psFit(this.closest('.card'))"
          onerror="window.psImgErr(this)"></div>
      </figure>` : (seal ? `<div ${r()}>${seal}</div>` : "");
    const rows = [["问题", g.problem, "p"], ["方法", g.method, "m"], ["结果", g.result, "r"]]
      .filter(([, t, k]) => t && (d !== "min" || k === "m"));
    const glance = rows.length
      ? `<div class="glance" data-act="detail" ${r()}>${rows.map(([l, t, k]) => `<p class="g-row g-${k}" lang="en"><span class="rh">${l}</span>${hi(t)}</p>`).join("")}</div>`
      : `<p class="tldr" lang="en" data-act="detail" ${r()}>${hi(c.tldr)}</p>`;
    const used = new Set(Object.values(c.roles || {}));
    const rest = rows.length && d !== "min" ? (c.sents || []).filter((_, k) => !used.has(k)).join(" ") : "";
    const kinds = (g.kinds || []).map((k) => `<span class="kind">${esc(k)}</span>`).join("");
    const why = whyHTML(c);
    const facts = factsHTML(c);
    const folio = `<div class="folio" ${r()}><span class="no">No.${String(idx).padStart(4, "0")}</span><span>${esc(c.primary)}</span>
          <span class="grow"></span><span>${esc(c.published)}</span><button class="tr-btn" data-act="translate" aria-label="翻译这篇">译</button></div>`;
    const head = `${g.name || kinds ? `<div class="kick" ${r()}>${g.name ? `<span class="name">${esc(g.name)}</span>` : ""}${kinds}</div>` : ""}
        <h2 lang="en" ${r()}>${esc(c.title)}</h2>
        ${why ? `<div class="why" ${r()}>${why}</div>` : ""}`;
    const restP = rest ? `<p class="rest" lang="en" data-act="detail"><span class="lbl">摘要其余</span>${hi(rest)}</p>` : "";
    const text = `${glance}
        ${restP}`;
    const meta = `<div class="meta" ${r()}>
          ${d !== "min" ? `<div class="byline">${authors}</div>${c.affiliations.length ? `<div class="affline">${c.affiliations.map(esc).join(" · ")}</div>` : ""}` : ""}
          ${facts ? `<div class="facts">${facts}</div>` : ""}
        </div>`;
    const tail = text + meta;
    const body = wideMQ.matches && c.fig   // wide: headline across; figure + rest of the abstract | problem/method/result + authors
      ? `<div class="card-body wide">${folio}<div class="headline">${head}</div><div class="spread"><div class="col-fig">${plate}${restP}</div><div class="col-text">${glance}${meta}</div></div></div>`
      : wideMQ.matches
        ? `<div class="card-body wide">${folio}<div class="spread nofig"><div class="col-text">${head}${plate}${tail}</div></div></div>`
        : `<div class="card-body${c.fig ? "" : " nofig"}">${folio}${head}${plate}${tail}</div>`;
    return `${body}
      <div class="actions">
        <button data-act="like" class="like ${c.liked ? "on" : ""}" aria-label="喜欢">${IC.like}<span>喜欢</span></button>
        <button data-act="save" class="save ${c.saved ? "on" : ""}" aria-label="收藏">${IC.save}<span>收藏</span></button>
        <button data-act="note" class="note ${c.note ? "on" : ""}" aria-label="笔记">${IC.note}<span>笔记</span></button>
        <button data-act="detail" aria-label="精读">${IC.read}<span>精读</span></button>
        <button data-act="pdf" aria-label="打开 PDF">${IC.pdf}<span>PDF</span></button>
        <button data-act="share" aria-label="分享">${IC.share}<span>分享</span></button>
        <button data-act="hide" aria-label="不感兴趣">${IC.hide}<span>不想看</span></button>
      </div>`;
  }

  function skeletonHTML(first) {
    return `<article class="card skeleton">
      <div class="folio"><span class="no">No.····</span><span class="grow"></span></div>
      ${first ? `<div class="sk-msg" role="status"><span class="sk-t">正在加载…</span><span class="sk-help"></span>
        <button class="btn ghost small hidden" id="sk-retry">再试一次</button></div>` : ""}
      <div class="sk" style="height:34%;margin-top:4px"></div>
      <div class="sk" style="height:30px;width:92%"></div><div class="sk" style="height:30px;width:70%"></div>
      <div class="sk" style="height:15px;width:96%;margin-top:6px"></div><div class="sk" style="height:15px;width:88%"></div>
      <div class="sk" style="height:15px;width:60%"></div></article>`;
  }

  // ---------------------------------------------------------------- fit figure and text to the card
  // Fixed rules, no hiding:
  //  * the figure always spans the full text width (no side margins). Its box is the image's natural
  //    height at that width, capped at 42% of the card; a taller image is cropped from the top
  //    (tap shows the whole figure), so it is never shrunk into a thumbnail.
  //  * the three paragraphs get the rest. They are clamped (… then 精读 shows everything); only if even
  //    2 lines each do not fit does the figure give back height, down to 24% of the card.
  const CLAMPS = [2, 3, 4, 5, 6, 8, 12, 40];
  let scrolling = false, scrollT = 0;
  const fitQueue = new Set();
  feedEl.addEventListener("scroll", () => {
    scrolling = true; clearTimeout(scrollT);
    scrollT = setTimeout(() => { scrolling = false; const q = [...fitQueue]; fitQueue.clear(); q.forEach(fitCard); }, 220);
  }, { passive: true });
  function fits(body) {   // offsets ignore the reveal transform, unlike scrollHeight
    const last = body.lastElementChild;
    return !last || last.offsetTop + last.offsetHeight <= body.offsetTop + body.clientHeight + 1;
  }
  function fitCard(el) {
    if (!el || !el.isConnected) return;
    if (scrolling) { fitQueue.add(el); return; }       // changing layout mid-swipe makes scroll-snap jump back
    const wide = $(".spread:not(.nofig)", el);
    const body = wide ? $(".col-text", el) : $(".card-body", el); if (!body || !body.clientHeight) return;   // hidden view: refit later
    if (document.fonts && document.fonts.status !== "loaded" && !el._fontWait) {
      el._fontWait = true;
      document.fonts.ready.then(() => { el._fontWait = false; requestAnimationFrame(() => fitCard(el)); });
    }
    const paras = $$(".g-row, .tldr", el);
    if (window.psJustify) paras.forEach((d) => window.psJustify.apply(d));   // phones: final line breaks before measuring
    const set = (n) => paras.forEach((d) => { d.style.webkitLineClamp = String(d.classList.contains("g-m") ? n + 1 : d.classList.contains("tldr") ? n * 2 : n); });
    const rest = $(".rest", el); if (rest) rest.style.display = "none";
    const facts = $(".facts", el), why = wide ? null : $(".why", el), h2 = wide ? null : $("h2", el);   // wide: headline is outside the text column
    if (facts) facts.style.display = ""; if (why) why.style.display = ""; if (h2) h2.style.webkitLineClamp = "";
    if ($(".plate", el)) $(".plate", el).style.display = "";
    const H = body.clientHeight;
    let plate = $(".plate", el);
    const img = plate && $("img", plate);
    let fig = 0, figMin = 0;
    if (wide && plate) {
      // figure: span the whole spread when that makes it clearly bigger (landscape figures), otherwise its own column
      const colFig = $(".col-fig", el), meta = $(".meta", body);
      const dens = reading.density;
      wide.classList.remove("pano");
      plate.style.height = "0px";
      const colW = colFig.clientWidth, colH = colFig.clientHeight, fullW = wide.clientWidth, H2 = wide.clientHeight;
      const ar = img && img.naturalWidth ? img.naturalHeight / img.naturalWidth : 0.6;
      const capFull = H2 * (dens === "min" ? 0.66 : dens === "full" ? 0.4 : 0.56);   // 详读: text first; 精简: picture first
      const hCol = Math.min((colW - 14) * ar + 14, colH), hFull = Math.min((fullW - 14) * ar + 14, capFull);
      const pano = hFull > hCol * 1.25;
      wide.classList.toggle("pano", pano);
      const natural = ((pano ? fullW : colW) - 14) * ar + 14;
      let room = pano ? capFull : (dens === "full" ? colH * 0.62 : colH);   // 详读: the figure gives way to text
      if (pano) {
        // how tall the text wants to be with everything shown: the figure takes what is left (never less than 30%)
        paras.forEach((d) => { d.style.webkitLineClamp = "40"; });
        if (rest) { colFig.appendChild(rest); rest.style.display = "-webkit-box"; rest.style.webkitLineClamp = "60"; }
        wide.classList.add("measuring");   // natural heights: the paragraphs must not stretch to the column while measured
        const need = Math.max([...body.children].reduce((a, x) => a + x.offsetHeight + 12, 0), rest ? rest.offsetHeight : 0);
        wide.classList.remove("measuring");
        if (rest) rest.style.display = "none";
        room = Math.max(H2 * 0.3, Math.min(capFull, H2 - 22 - need));
      }
      plate.style.height = Math.min(natural, room) + "px";
      plate.classList.toggle("crop", natural > room + 2);
      // the rest of the abstract: under the figure while there is room there, otherwise in the text column
      if (rest) {
        const leftSpare = pano ? Infinity : colH - plate.offsetHeight - 16;
        const target = leftSpare > 90 ? colFig : body;
        if (rest.parentNode !== target) { if (target === body) body.insertBefore(rest, meta); else colFig.appendChild(rest); }
      }
      plate = null;          // the text column below is fitted on its own
    }
    if (plate) {
      const W = plate.clientWidth;
      const natural = img && img.naturalWidth ? (W - 14) * img.naturalHeight / img.naturalWidth + 14 : H * 0.34;  // loading: placeholder
      fig = Math.min(natural, H * (reading.density === "min" ? 0.55 : 0.4));
      figMin = Math.min(natural, H * (reading.density === "full" ? 0.18 : 0.24));
      plate.style.height = fig + "px";
      plate.classList.toggle("crop", natural > fig + 2);
    }
    // largest clamp that fits with the full figure
    let n = CLAMPS.length - 1;
    for (; n > 0; n--) { set(CLAMPS[n]); if (fits(body)) break; }
    set(CLAMPS[n]);
    // 详读: the three paragraphs come first; the figure gives back height until they are complete
    if (reading.density === "full" && plate) {
      set(40);
      while (!fits(body) && fig > figMin) { fig = Math.max(figMin, fig - 12); plate.style.height = fig + "px"; plate.classList.add("crop"); }
      if (!fits(body)) { for (n = CLAMPS.length - 1; n > 0; n--) { set(CLAMPS[n]); if (fits(body)) break; } }
    }
    // still overflowing at 2 lines: let the figure give back height (cropped from the top)
    while (plate && !fits(body) && fig > figMin) {
      fig = Math.max(figMin, fig - 12);
      plate.style.height = fig + "px";
      plate.classList.add("crop");
    }
    // still too much: drop the least useful bits in order, then shrink the figure further, then hide it
    for (const step of [() => facts && (facts.style.display = "none"), () => why && (why.style.display = "none"),
                        () => h2 && (h2.style.webkitLineClamp = "2")]) {
      if (fits(body)) break;
      step();
    }
    while (plate && !fits(body) && fig > H * 0.14) { fig -= 12; plate.style.height = fig + "px"; plate.classList.add("crop"); }
    if (plate && !fits(body)) plate.style.display = "none";
    // then give spare lines one at a time: method first, then result, then problem
    const order = [".g-m", ".g-r", ".g-p", ".tldr"].map((k) => $(k, el)).filter(Boolean);
    const cur = new Map(order.map((d) => [d, parseInt(d.style.webkitLineClamp, 10) || 3]));
    for (let grew = true; grew;) {
      grew = false;
      for (const d of order) {
        const v = cur.get(d); if (v >= 40) continue;
        d.style.webkitLineClamp = String(v + 1);
        if (fits(body) && d.scrollHeight > d.clientHeight + 1) { cur.set(d, v + 1); grew = true; }
        else if (fits(body)) { cur.set(d, 40); d.style.webkitLineClamp = "40"; }   // already shows everything
        else d.style.webkitLineClamp = String(v);
      }
    }
    if (plate && img && img.naturalWidth) {        // re-check crop against the final box
      const natural = (plate.clientWidth - 14) * img.naturalHeight / img.naturalWidth + 14;
      plate.classList.toggle("crop", natural > fig + 2);
    }
    // space left over: show the rest of the abstract
    // wide: the rest fills the space under the figure (or, under a panorama figure, the left column)
    const restInText = rest && rest.parentNode === body;
    const restFits = () => (wide && !restInText ? rest.getBoundingClientRect().bottom <= wide.getBoundingClientRect().bottom + 1 : fits(body));
    if (rest && ((wide && !restInText) || fits(body))) {
      rest.style.display = "-webkit-box";
      window.psJustify?.apply(rest);
      let lines = wide ? 60 : 30; rest.style.webkitLineClamp = String(lines);
      while (lines >= 2 && !restFits()) { lines -= 1; rest.style.webkitLineClamp = String(lines); }
      if (lines < 2) rest.style.display = "none";
    }
  }
  window.psFit = fitCard;
  const refitAll = () => $$(".card:not(.skeleton)", feedEl).forEach(fitCard);
  const refitSoon = () => { clearTimeout(refitAll._t); refitAll._t = setTimeout(refitAll, 120); };
  window.addEventListener("resize", refitSoon);
  // the feed's height can change without a window resize (WebView bars, first layout): watch it directly
  if (window.ResizeObserver) {
    let lastH = 0;
    new ResizeObserver((es) => { const h = Math.round(es[0].contentRect.height); if (h && h !== lastH) { lastH = h; refitSoon(); } }).observe(feedEl);
  }
  // web fonts change line lengths: refit once they arrive (otherwise fallback-font metrics leave gaps)
  if (document.fonts) {
    document.fonts.ready.then(() => requestAnimationFrame(refitAll));
    document.fonts.addEventListener("loadingdone", () => requestAnimationFrame(refitAll));
  }

  // A figure that fails to load (the computer was still fetching it, the phone's connection dropped) is tried again
  // a few times before the card gives up its picture; one failed request must not leave a card without its figure.
  const RETRY_MS = [1500, 4000, 10000];
  window.psImgErr = (img) => {
    const t = +(img.dataset.tries || 0);
    if (t < RETRY_MS.length) {
      img.dataset.tries = String(t + 1);
      const base = img.dataset.src || (img.dataset.src = img.getAttribute("src"));
      setTimeout(() => { if (img.isConnected) img.src = base + (base.includes("?") ? "&" : "?") + "retry=" + (t + 1) + "-" + Date.now(); }, RETRY_MS[t]);
      return;
    }
    const k = img.closest(".card"), p = img.closest(".plate"); if (!p) return;
    const s = p.querySelector(".seal");
    if (s) { s.classList.add("inline"); p.after(s); }
    p.remove(); window.psFit(k);
  };
  // the figures of a batch's first cards are loaded before the batch is shown: the feed never starts on a card
  // whose picture is still missing. Resolves on load or after the last retry; never waits longer than `ms`.
  function loadImg(url) {
    return new Promise((done) => {
      let t = 0;
      const im = new Image();
      im.onload = () => done(true);
      im.onerror = () => { if (t < 2) setTimeout(() => { im.src = url + (url.includes("?") ? "&" : "?") + "pre=" + (++t) + "-" + Date.now(); }, 1200 * (t + 1)); else done(false); };
      im.src = url;
    });
  }
  function figuresReady(cards, k, ms) {
    const urls = cards.slice(0, k).filter((c) => c.fig).map((c) => abs(c.fig));
    if (!urls.length) return Promise.resolve();
    return Promise.race([Promise.all(urls.map(loadImg)), new Promise((r) => setTimeout(r, ms))]);
  }

  function appendCards(cards) {
    $$(".card.skeleton, .feed-end", feedEl).forEach((x) => x.remove());
    const frag = document.createDocumentFragment();
    for (const c of cards) {
      if (state.cards.some((x) => x.id === c.id)) continue;
      state.cards.push(c);
      c._no = ++state.serial;
      const el = document.createElement("article");
      el.className = "card"; el.dataset.id = c.id;
      el.innerHTML = cardHTML(c, c._no);
      frag.appendChild(el);
      io.observe(el);
    }
    ls.set("serial", state.serial);
    feedEl.appendChild(frag);
    requestAnimationFrame(refitAll);
    if (!state.offline) ls.set("cache", state.cards.slice(-40));
    const first = $(".card", feedEl);
    if (first && state.cards.length <= cards.length) {
      first.classList.add("in");
      if (!ls.get("hinted", false)) {
        const h = document.createElement("div");
        h.className = "swipe-hint"; h.innerHTML = wideMQ.matches ? "↓<span>滚轮或 ↓ 键看下一篇 · L 喜欢</span>" : "↑<span>上滑看下一篇 · 双击喜欢</span>";
        first.appendChild(h); ls.set("hinted", true);
        setTimeout(() => h.remove(), 4500);
      }
    }
  }

  wideMQ.addEventListener("change", () => rerenderCards());
  function rerenderCards() {
    $$(".card:not(.skeleton)", feedEl).forEach((el) => {
      const c = state.cards.find((x) => x.id === el.dataset.id);
      if (c) el.innerHTML = cardHTML(c, c._no);
    });
    requestAnimationFrame(refitAll);
  }

  function showMsg(html) {
    const m = $("#feed-msg");
    if (!html) { m.classList.add("hidden"); return; }
    m.innerHTML = html; m.classList.remove("hidden");
  }

  async function loadMore() {
    if (state.loading) return;
    state.loading = true;
    if (!state.cards.length) { feedEl.innerHTML = skeletonHTML(true); waitHints(); }
    else if (!$(".card.skeleton", feedEl)) feedEl.insertAdjacentHTML("beforeend", skeletonHTML());   // visible "loading next" page at the end
    try {
      const pre = state.prefetch; state.prefetch = null;   // started at boot, in parallel with the profile
      const r = await (pre || api("/api/feed", { method: "POST", body: { n: 6, pin: state.pin }, timeout: 40000 }));
      state.pin = null;
      if (state.offline) { state.offline = false; $(".offline-bar")?.remove(); }
      if (!r.cards.length) {
        const j = r.job || {};
        const failed = j.state === "error";
        const html = r.indexed === 0 && failed
          ? `<div class="big">论文库没能建好</div><div class="small">${esc(j.last_error || "同步出错")}<br>请检查网络：国内访问 arXiv 通常需要开代理${j.retry_at ? `<br>${esc(j.retry_at.slice(11, 16))} 自动重试` : ""}</div><button class="btn ghost" id="retry" data-sync="1">重新同步</button>`
          : r.indexed === 0
          ? `<div class="big">正在建立论文库</div><div class="small">${esc(j.step || "")} ${esc(j.ingest || "")} ${esc(j.step === "embedding" ? j.embed || "" : "")}<br>首次建库约 10–30 分钟</div><button class="btn ghost" id="retry">刷新</button>`
          : r.pending
          ? `<div class="big">正在更新</div><div class="small">还有 ${Number(r.pending).toLocaleString()} 篇正在建立索引<br>${esc(j.step || "")} ${esc(j.embed || "")}</div><button class="btn ghost" id="retry">再试一次</button>`
          : `<div class="big">已经看完了</div><div class="small">可在设置中增加预印本保留天数、放宽主题贴合或重置已看</div><button class="btn ghost" id="retry">再试一次</button>`;
        if (!state.cards.length) {
          feedEl.innerHTML = "";
          showMsg(html);
          $("#retry")?.addEventListener("click", async (e) => {
            if (e.target.dataset.sync) { try { await api("/api/sync", { method: "POST" }); } catch (_) {} }
            showMsg(""); loadMore();
          });
        } else {   // cards already shown: end the feed with a page that says why, instead of just stopping
          $$(".card.skeleton, .feed-end", feedEl).forEach((x) => x.remove());
          const end = document.createElement("div");
          end.className = "feed-end"; end.innerHTML = html;
          feedEl.appendChild(end);
          $("#retry", end)?.addEventListener("click", () => { end.remove(); loadMore(); });
        }
      } else {
        // first batch: wait for the first two figures (the loading card is showing meanwhile); later batches arrive
        // while the reader is still on earlier cards, so their next figures are fetched before they are reached
        await figuresReady(r.cards, state.cards.length ? 3 : 2, state.cards.length ? 6000 : 10000);
        showMsg("");
        appendCards(r.cards);
        r.cards.slice(3).forEach((c) => { if (c.fig) loadImg(abs(c.fig)); });   // the rest of the batch: warm the cache
      }
    } catch (e) {
      $$(".card.skeleton", feedEl).forEach((x) => x.remove());
      if (!state.cards.length) {
        const cache = ls.get("cache", []);
        if (cache.length) {
          state.offline = true;
          appendCards(cache);
          const bar = document.createElement("div");
          bar.className = "offline-bar"; bar.textContent = "离线 · 显示缓存";
          $("#view-feed").appendChild(bar);
        } else {
          showMsg(`<div class="big">无法连接</div><div class="small">${esc(server() || location.origin)}</div><button class="btn ghost" id="retry">重试</button>`);
          $("#retry")?.addEventListener("click", async (e) => {
            if (e.target.dataset.sync) { try { await api("/api/sync", { method: "POST" }); } catch (_) {} }
            showMsg(""); loadMore();
          });
        }
      } else {
        toast("加载失败：" + e.message);
      }
    } finally { state.loading = false; clearTimeout(waitHints.t1); clearTimeout(waitHints.t2); }
  }
  // the first batch can take a while (computer just started, a sync running, a slow Tailscale relay): say so
  function waitHints() {
    clearTimeout(waitHints.t1); clearTimeout(waitHints.t2);
    waitHints.t1 = setTimeout(() => {
      const h = $(".sk-help", feedEl); if (!h) return;
      h.textContent = "加载较慢，服务可能正在启动或同步";
    }, 6000);
    waitHints.t2 = setTimeout(() => {
      const t = $(".sk-t", feedEl), h = $(".sk-help", feedEl), b = $("#sk-retry"); if (!t) return;
      t.textContent = "服务器无响应";
      h.textContent = "";
      b.classList.remove("hidden");
      b.onclick = () => location.reload();
    }, 20000);
  }

  // dwell tracking → view / skip events; reveal animation; prefetch when near the end
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      const id = en.target.dataset.id;
      if (en.isIntersecting && en.intersectionRatio > 0.6) {
        leaveCurrent();
        state.current = id; state.enterTs = Date.now();
        en.target.classList.add("in");
        const t = en.target; requestAnimationFrame(() => fitCard(t));
        const idx = state.cards.findIndex((c) => c.id === id);
        if (idx >= state.cards.length - 3 && !state.offline) loadMore();
      } else if (!en.isIntersecting) {
        en.target.classList.remove("in");   // replay the reveal next time it comes into view
      }
    }
  }, { root: feedEl, threshold: [0, 0.6] });
  function leaveCurrent() {
    if (!state.current || state.offline) return;
    const dwell = (Date.now() - state.enterTs) / 1000;
    if (dwell >= 1.5) countRead(state.current);
    sendEvent(state.current, dwell < 1.5 ? "skip" : "view", { dwell });
    state.current = null;
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) leaveCurrent();
    else { if (state.current == null) state.enterTs = Date.now(); checkUpdate(); }
  });

  // ---------------------------------------------------------------- UI updates without reinstalling
  let webVersion = null;
  async function checkUpdate() {
    if (bundled && native) return;   // an old APK with the UI baked in cannot reload a newer one
    try {
      const st = await api("/api/status", { timeout: 8000 });
      if (!st.web_version) return;
      if (webVersion == null) { webVersion = st.web_version; return; }
      if (st.web_version !== webVersion && !$(".update-bar")) {
        const bar = document.createElement("button");
        bar.className = "update-bar"; bar.textContent = "界面有更新 · 点此载入";
        bar.onclick = () => loadNewUI();
        $("#app").appendChild(bar);
      }
    } catch { /* offline: try next time */ }
  }

  // Reloading straight away left a blank screen while the new page crossed a slow (Tailscale relay) link. Keep
  // this page up behind a start-up screen, fetch the new page and its versioned scripts and styles into the
  // cache first, then reload: the reload itself only has to fetch the small page.
  let loadingUI = false;
  async function loadNewUI() {
    if (loadingUI) return;
    loadingUI = true;
    leaveCurrent();
    const el = document.createElement("div");
    el.id = "boot-splash"; el.setAttribute("role", "status"); el.setAttribute("aria-live", "polite");
    el.innerHTML = `<div class="bs-t">Paper<i>Scroll</i></div><div class="bs-bar"><i></i></div><div class="bs-msg">正在下载新界面…</div>`
      + `<div class="bs-help">连接较慢（经 Tailscale 中转时常见），请稍候。</div><button type="button">取消</button>`;
    document.body.appendChild(el);
    const slow = setTimeout(() => el.classList.add("slow", "stuck"), 6000);
    let cancelled = false;
    el.querySelector("button").onclick = () => { cancelled = true; clearTimeout(slow); el.remove(); loadingUI = false; };
    try {
      const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 45000);
      const html = await (await fetch(location.pathname + "?_=" + Date.now(), { cache: "no-store", credentials: "include", signal: ctl.signal })).text();
      const urls = [...new Set([...html.matchAll(/(?:src|href)="([^"]+\?v=[^"]+)"/g)].map((m) => new URL(m[1], location.href).href))];
      await Promise.all(urls.map((u) => new Promise((ok) => {   // <link rel=prefetch> goes through the WebView's own cache
        const l = document.createElement("link"); l.rel = "prefetch"; l.href = u;
        l.onload = l.onerror = ok; document.head.appendChild(l);
      })));
      clearTimeout(t);
    } catch { /* could not fetch ahead: reload anyway, the page's own start-up screen takes over */ }
    if (cancelled) return;
    el.querySelector(".bs-msg").textContent = "正在载入…";
    location.reload();
  }

  // strong implicit signals for the recommender (figure, close reading, links, share), once per card and kind
  const engaged = new Set();
  function engage(c, kind) {
    if (!c || state.offline) return;
    const k = c.id + "|" + kind;
    if (engaged.has(k)) return;
    engaged.add(k); sendEvent(c.id, kind);
  }

  const pending = ls.get("pending", []);
  async function sendEvent(id, kind, extra = {}) {
    // eid lets the server drop a resend of an event it already stored (a timed-out request may have arrived)
    const ev = { id, kind, eid: Date.now().toString(36) + Math.random().toString(36).slice(2, 8), ...extra };
    try { await api("/api/event", { method: "POST", body: ev, timeout: 8000 }); }
    catch { pending.push(ev); ls.set("pending", pending.slice(-200)); }
  }
  let flushing = false;
  async function flushPending() {
    if (flushing) return;   // two overlapping flushes would send the same event twice
    flushing = true;
    try {
      while (pending.length) {
        try { await api("/api/event", { method: "POST", body: pending[0], timeout: 8000 }); pending.shift(); ls.set("pending", pending); }
        catch { return; }
      }
    } finally { flushing = false; }
  }

  // taps: buttons, plus double-tap anywhere else on the card = like
  let lastTap = { t: 0, x: 0, y: 0 };
  feedEl.addEventListener("click", (e) => {
    const el = e.target.closest(".card"); if (!el || el.classList.contains("skeleton")) return;
    const c = state.cards.find((x) => x.id === el.dataset.id);
    const b = e.target.closest("[data-act]");
    const now = Date.now();
    const dbl = now - lastTap.t < 320 && Math.hypot(e.clientX - lastTap.x, e.clientY - lastTap.y) < 40;
    lastTap = { t: now, x: e.clientX, y: e.clientY };
    if (dbl && !(b && b.closest(".actions"))) {
      clearTimeout(feedEl._zoomT);
      burst(el, e.clientX, e.clientY);
      if (!c.liked) act("like", c, $(".actions .like", el), el);
      else haptic("LIGHT");
      return;
    }
    const link = e.target.closest("[data-u]");
    if (link) { engage(c, "link"); openUrl(link.dataset.u); return; }
    if (!b) return;
    if (b.dataset.act === "zoom" || (b.dataset.act === "detail" && !b.closest(".actions"))) {   // wait: may become a double tap
      clearTimeout(feedEl._zoomT);
      const k = b.dataset.act;
      feedEl._zoomT = setTimeout(() => { engage(c, k === "zoom" ? "fig" : "read"); k === "zoom" ? openViewer(abs(c.fig)) : openDetail(c); }, 330);
      return;
    }
    act(b.dataset.act, c, b, el);
  });

  function burst(cardEl, x, y) {
    const r = cardEl.getBoundingClientRect();
    const h = document.createElement("div");
    h.className = "burst"; h.innerHTML = IC.heart;
    h.style.left = (x - r.left) + "px"; h.style.top = (y - r.top) + "px";
    cardEl.appendChild(h);
    setTimeout(() => h.remove(), 850);
  }

  function popBtn(btn) { if (!btn || reduceMotion) return; btn.classList.remove("pop"); void btn.offsetWidth; btn.classList.add("pop"); }

  function act(kind, c, btn, cardEl) {
    if (kind === "like" || kind === "save") {
      const key = kind === "like" ? "liked" : "saved";
      c[key] = !c[key];
      btn?.classList.toggle("on", c[key]);
      if (c[key]) { popBtn(btn); haptic(kind === "like" ? "MEDIUM" : "LIGHT"); }
      sendEvent(c.id, c[key] ? kind : "un" + kind);
      toast(c[key] ? (kind === "like" ? "喜欢 · 会推荐更多类似的" : "已收进书房") : "已取消");
    } else if (kind === "hide") {
      c.hidden = true;
      sendEvent(c.id, "hide");
      haptic("LIGHT");
      toast("少推这类");
      const next = cardEl?.nextElementSibling;
      if (next) next.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" });
    } else if (kind === "note") {
      openNote(c, btn);
    } else if (kind === "share") {
      engage(c, "share"); share(c);
    } else if (kind === "pdf") {
      engage(c, "link");
      // bioRxiv / medRxiv do not let programs download their PDFs: those open in the browser, like papers without one
      const inApp = window.psReader && c.pdf_url && !/^(biorxiv|medrxiv)$/.test(c.source || "");
      if (inApp) window.psReader.open(c, "pdf"); else openUrl(c.pdf_url || c.page_url || c.arxiv_url);
    } else if (kind === "detail") {
      engage(c, "read"); openDetail(c);
    } else if (kind === "translate") {
      translateCard(c, cardEl, btn);
    }
  }

  // ---------------------------------------------------------------- refresh: button + pull-down on the first card
  async function refreshFeed(fromPull) {
    checkUpdate();
    const btn = $("#btn-refresh");
    btn.classList.add("spin");
    haptic("LIGHT");
    leaveCurrent();
    state.cards = []; state.offline = false; $(".offline-bar")?.remove();
    io.disconnect();
    feedEl.scrollTop = 0;
    feedEl.innerHTML = "";
    await loadMore();
    btn.classList.remove("spin");
    if (!fromPull && state.cards.length) toast("换了一批");
  }
  $("#btn-refresh").addEventListener("click", () => refreshFeed(false));

  const ptr = $("#ptr");
  let pull = null;
  feedEl.addEventListener("touchstart", (e) => {
    pull = feedEl.scrollTop <= 0 && !state.loading ? { y: e.touches[0].clientY, d: 0 } : null;
  }, { passive: true });
  feedEl.addEventListener("touchmove", (e) => {
    if (!pull) return;
    pull.d = Math.max(0, e.touches[0].clientY - pull.y);
    if (feedEl.scrollTop > 0) { pull = null; ptr.style.opacity = 0; return; }
    const d = Math.min(pull.d, 140);
    ptr.style.opacity = Math.min(1, d / 60);
    ptr.style.transform = `translate(-50%, ${-60 + d * 0.75}px)`;
    const ready = d > 90;
    if (ready && !ptr.classList.contains("ready")) haptic("LIGHT");
    ptr.classList.toggle("ready", ready);
    $(".ptr-text", ptr).textContent = ready ? "松手换一批" : "下拉换一批";
    $(".ptr-seal svg", ptr).style.transform = `rotate(${d * 2.6}deg)`;
  }, { passive: true });
  feedEl.addEventListener("touchend", async () => {
    if (!pull) return;
    const go = pull.d > 90 && ptr.classList.contains("ready");
    pull = null;
    if (go) {
      ptr.classList.add("loading"); $(".ptr-text", ptr).textContent = "正在排新的一期…";
      await refreshFeed(true);
      ptr.classList.remove("loading");
    }
    ptr.classList.remove("ready");
    ptr.style.transition = "transform .3s, opacity .3s";
    ptr.style.opacity = 0; ptr.style.transform = "translate(-50%, -60px)";
    setTimeout(() => (ptr.style.transition = ""), 320);
  });

  // ---------------------------------------------------------------- translation (only on request)
  // A tap on 译 translates this paper's title and abstract sentences (DeepL or the AI tool on the computer, cached there);
  // a second tap shows the original again. Selecting any text offers to translate just the selection.
  const LANG_ATTR = { "ZH-HANS": "zh-Hans", "ZH-HANT": "zh-Hant", "EN-US": "en", "PT-BR": "pt" };
  const langAttr = (l) => LANG_ATTR[l] || (l || "zh").toLowerCase();
  const TR_WAIT = 300000;   // the AI tool can take a minute or more (the computer gives up at 280 s)
  // who translates now ("deepl" | "ai" | null): the AI tool is slow, so the reader is told it is working
  let trActive;
  const trInfo = () => api("/api/translate/info").then((t) => { trActive = t.active; return t; });
  const trHint = () => trActive === "ai" ? "正在用 AI 工具翻译，通常要半分钟到一分钟…" : "正在翻译…";
  async function trStart(btn) {   // false: already running
    if (btn?.classList.contains("busy")) { toast(trHint(), 2400); return false; }
    if (btn) { btn.classList.add("busy"); btn.textContent = "翻译中"; }
    if (trActive === undefined) await Promise.race([trInfo().catch(() => {}), new Promise((r) => setTimeout(r, 1200))]);
    if (trActive === "ai") toast(trHint(), 3500);
    return true;
  }
  function trEnd(btn) { if (btn) { btn.classList.remove("busy"); if (btn.textContent === "翻译中") btn.textContent = "译"; } }
  async function getTranslation(c) {
    if (c._tr) return c._tr;
    c._tr = await api("/api/translate", { method: "POST", body: { id: c.id }, timeout: TR_WAIT });
    return c._tr;
  }
  function trError(e) {
    const m = e.message || "";
    toast(/no translation engine/.test(m) ? "先在设置里填 DeepL key，或开启 AI 工具"
      : /no DeepL/.test(m) ? "先在设置里填 DeepL key" : /AI tool is off/.test(m) ? "先在设置里开启 AI 工具"
      : /quota/.test(m) ? "DeepL 本月额度用完了" : "翻译失败：" + m.replace(/^AI tool: /, ""), 2600);
  }
  async function translateCard(c, el, btn) {
    if (!el) return;
    if (el._orig) {   // back to the original
      for (const [node, html, lang] of el._orig) { node.innerHTML = html; node.setAttribute("lang", lang); }
      el._orig = null; el.classList.remove("translated"); btn?.classList.remove("on"); if (btn) btn.textContent = "译";
      fitCard(el); return;
    }
    if (!(await trStart(btn))) return;
    let tr;
    try { tr = await getTranslation(c); } catch (e) { trError(e); return; } finally { trEnd(btn); }
    const L = langAttr(tr.lang), roles = c.roles || {}, S = tr.sents || [];
    const orig = [];
    const swap = (node, html) => { if (!node) return; window.psJustify?.restore(node); orig.push([node, node.innerHTML, node.getAttribute("lang") || "en"]); node.innerHTML = html; node.setAttribute("lang", L); };
    swap($("h2", el), esc(tr.title));
    const lbl = { p: "问题", m: "方法", r: "结果" }, key = { p: "problem", m: "method", r: "result" };
    for (const k of ["p", "m", "r"]) {
      const row = $(".g-" + k, el), i = roles[key[k]];
      if (row && i != null && S[i]) swap(row, `<span class="rh">${lbl[k]}</span>${hi(S[i])}`);
    }
    const used = new Set(Object.values(roles));
    const rest = $(".rest", el);
    const sep = /^(zh|ja)/.test(L) ? "" : " ";   // no space between CJK sentences
    if (rest) swap(rest, `<span class="lbl">摘要其余</span>${hi(S.filter((_, k) => !used.has(k)).join(sep))}`);
    const tldr = $(".tldr", el);
    if (tldr) swap(tldr, hi(S.slice(0, 2).join(sep)));
    el._orig = orig; el.classList.add("translated");
    if (btn) { btn.classList.add("on"); btn.textContent = "原文"; }
    fitCard(el);
  }
  async function translateSheet(c, btn) {
    const box = $("#sheet-content");
    if (box._orig) {
      for (const [node, html, lang] of box._orig) { node.innerHTML = html; node.setAttribute("lang", lang); }
      box._orig = null; btn.classList.remove("on"); btn.textContent = "译";
      window.psJustify?.apply($(".abs", box)); return;
    }
    if (!(await trStart(btn))) return;
    let tr;
    try { tr = await getTranslation(c); } catch (e) { trError(e); return; } finally { trEnd(btn); }
    const L = langAttr(tr.lang), orig = [];
    const swap = (node, html) => { if (!node) return; orig.push([node, node.innerHTML, node.getAttribute("lang") || "en"]); node.innerHTML = html; node.setAttribute("lang", L); };
    swap($("h3", box), esc(tr.title));
    const abs = $(".abs", box);
    window.psJustify?.restore(abs);   // translate the original sentences, not the justified lines
    if (abs) {
      const sep = /^(zh|ja)/.test(L) ? "" : " ";
      swap(abs, $$(":scope > span", abs).map((sp, i) => `<span class="${sp.className}">${tr.sents[i] != null ? hi(tr.sents[i]) : sp.innerHTML}</span>`).join(sep));
    }
    box._orig = orig; btn.classList.add("on"); btn.textContent = "原文";
  }

  // translate a selection: a small 译 button appears under the selected text
  const selBtn = document.createElement("button");
  selBtn.className = "sel-tr hidden"; selBtn.textContent = "译 选中内容";
  const selPop = document.createElement("div");
  selPop.className = "tr-pop hidden";
  document.addEventListener("DOMContentLoaded", () => { $("#app").append(selBtn, selPop); });
  if (document.readyState !== "loading") $("#app")?.append(selBtn, selPop);
  let selText = "", selT = 0;
  document.addEventListener("selectionchange", () => {
    clearTimeout(selT);
    selT = setTimeout(() => {
      const sel = document.getSelection();
      let t = "";
      if (sel && !sel.isCollapsed && sel.rangeCount) {   // without our own labels (问题 / 方法 / 结果 …)
        const frag = sel.getRangeAt(0).cloneContents();
        for (const x of frag.querySelectorAll(".rh, .lbl, .w-lb, .tr-btn, .jhy")) x.textContent = "";
        t = frag.textContent.replace(/­/g, "").replace(/\s+/g, " ").trim();
      }
      const node = sel && sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement);
      if (t.length < 2 || t.length > 4000 || !node || !node.closest("#feed, #sheet, #library, #reader")) { selBtn.classList.add("hidden"); return; }
      selText = t;
      const r = sel.getRangeAt(0).getBoundingClientRect(), app = $("#app").getBoundingClientRect();
      const top = Math.min(r.bottom - app.top + 10, app.height - 120);
      selBtn.style.top = Math.max(8, top) + "px";
      selBtn.style.left = Math.min(Math.max(8, r.left - app.left + r.width / 2 - 56), app.width - 128) + "px";
      selBtn.classList.remove("hidden");
    }, 350);
  });
  selBtn.addEventListener("pointerdown", (e) => e.preventDefault());   // keep the selection while tapping
  selBtn.addEventListener("click", async () => {
    const text = selText; selBtn.classList.add("hidden");
    selPop.innerHTML = `<div class="tp-src">${esc(text.length > 160 ? text.slice(0, 160) + "…" : text)}</div><div class="tp-out">${esc(trHint())}</div>`;
    selPop.classList.remove("hidden");
    try {
      const r = await api("/api/translate", { method: "POST", body: { texts: [text] }, timeout: TR_WAIT });
      $(".tp-out", selPop).textContent = r.texts[0];
      $(".tp-out", selPop).setAttribute("lang", langAttr(r.lang));
    } catch (e) { selPop.classList.add("hidden"); trError(e); }
  });
  document.addEventListener("pointerdown", (e) => { if (!selPop.contains(e.target) && e.target !== selBtn) selPop.classList.add("hidden"); }, true);

  // ---------------------------------------------------------------- sheet / viewer
  function openSheet(html) {
    $("#sheet-content").innerHTML = html;
    $("#sheet").classList.remove("hidden");
  }
  const closeSheet = () => $("#sheet").classList.add("hidden");
  $(".sheet-backdrop").addEventListener("click", closeSheet);

  function openDetail(c) {
    const roles = c.roles || {}, tag = {};
    for (const [k, v] of Object.entries(roles)) tag[v] = k[0];
    const sents = c.sents && c.sents.length ? c.sents : [c.abstract];
    const g = c.glance || {};
    const facts = factsHTML(c);
    openSheet(`
      <div class="kicker">${esc(c.primary)} · ${esc(c.published)}${c.venue ? " · " + esc(c.venue) : ""}${tierText(c) ? " · " + tierText(c) : ""}</div>
      <button class="tr-btn sheet-tr" aria-label="翻译这篇">译</button>
      <h3 lang="en">${esc(c.title)}</h3>
      ${c.fig ? `<figure class="sheet-fig" data-zoom="${esc(abs(c.fig))}"><img alt="Key figure" src="${esc(abs(c.fig))}" onerror="this.parentNode.remove()"></figure>` : ""}
      ${g.name || (g.kinds || []).length ? `<div class="kick">${g.name ? `<span class="name">${esc(g.name)}</span>` : ""}${(g.kinds || []).map((k) => `<span class="kind">${esc(k)}</span>`).join("")}</div>` : ""}
      ${Object.keys(roles).length ? `<div class="legend"><span class="lg-p">问题</span><span class="lg-m">方法</span><span class="lg-r">结果</span><em>原文摘要，按句子作用着色</em></div>` : ""}
      <p class="abs" lang="en">${sents.map((t, i) => `<span class="${tag[i] ? "s-" + tag[i] : ""}">${hi(t)}</span>`).join(" ")}</p>
      <button class="read-full" data-full="html">读全文<span>正文 · 图表 · 公式，点段落即可翻译</span></button>
      ${facts ? `<div class="facts">${facts}</div>` : ""}
      ${authorsAll(c)}
      ${c.comment ? `<p class="meta-line">COMMENT · ${esc(c.comment)}</p>` : ""}
      <p class="meta-line">${!c.source || c.source === "arxiv" ? `arXiv:${esc(c.id)} · ${esc(c.categories.join(" "))}` : `${esc(c.doi ? "DOI " + c.doi : c.id)} · ${esc((c.tags || []).join(" · "))}`}</p>
      <div class="links">
        ${c.pdf_url && !/^(biorxiv|medrxiv)$/.test(c.source || "") ? `<button data-full="pdf">PDF</button>` : ""}
        <button data-u="${esc(c.page_url || c.arxiv_url)}">${esc(c.page_label || "arXiv 页面")}</button>
        ${c.doi ? `<button data-u="https://doi.org/${esc(c.doi)}">DOI</button>` : ""}
      </div>`);
    $$("#sheet-content [data-u]").forEach((b) => b.addEventListener("click", () => openUrl(b.dataset.u)));
    $$("#sheet-content [data-full]").forEach((b) => b.addEventListener("click", () => {
      engage(c, "link");
      if (window.psReader) window.psReader.open(c, b.dataset.full); else openUrl(b.dataset.full === "pdf" ? c.pdf_url : c.html_url);
    }));
    $("#sheet-content .sheet-fig")?.addEventListener("click", (e) => openViewer(e.currentTarget.dataset.zoom));
    $("#sheet-content")._orig = null;
    $("#sheet-content .sheet-tr").addEventListener("click", (e) => translateSheet(c, e.currentTarget));
    window.psJustify?.apply($("#sheet-content .abs"));
  }

  function openNote(c, btn) {
    openSheet(`<div class="kicker">Marginalia · 笔记</div><h3>${esc(c.title)}</h3>
      <textarea id="note-text" rows="5" placeholder="笔记">${esc(c.note)}</textarea>
      <div class="btn-row" style="margin-top:12px"><button class="btn" id="note-save">保存</button><button class="btn ghost" id="note-cancel">取消</button></div>`);
    $("#note-cancel").onclick = closeSheet;
    $("#note-save").onclick = () => {
      c.note = $("#note-text").value.trim();
      sendEvent(c.id, "comment", { text: c.note });
      btn?.classList.toggle("on", !!c.note);
      closeSheet(); toast("笔记已保存");
    };
  }

  // ---------------------------------------------------------------- figure viewer: pinch, drag, double tap
  // The page itself cannot be zoomed (the app's layout depends on it), so the viewer does its own gestures:
  // two fingers zoom around the point between them, one finger drags a zoomed figure, a double tap zooms in
  // or back out where it lands, a tap beside the figure (or the back button) closes. Mouse wheel zooms too.
  const viewer = $("#viewer"), stage = $(".viewer-scroll", viewer), vimg = $("img", viewer);
  const V = { z: 1, tx: 0, ty: 0, bw: 0, bh: 0, ox: 0, oy: 0, ptrs: new Map(), pinch: null, pan: null, lastTap: 0, tapT: 0 };
  function vLayout() {   // the figure fitted to the screen at zoom 1
    const W = stage.clientWidth, H = stage.clientHeight, iw = vimg.naturalWidth || 1, ih = vimg.naturalHeight || 1;
    const fit = Math.min(W / iw, H / ih);
    V.bw = iw * fit; V.bh = ih * fit; V.ox = (W - V.bw) / 2; V.oy = (H - V.bh) / 2;
    vimg.style.width = V.bw + "px"; vimg.style.height = V.bh + "px";
  }
  function vApply(animate) {
    const W = stage.clientWidth, H = stage.clientHeight, w = V.bw * V.z, h = V.bh * V.z;
    // keep the figure on screen: centred while smaller than the screen, edges never pulled inside otherwise
    let left = V.ox + V.tx, top = V.oy + V.ty;
    left = w <= W ? (W - w) / 2 : Math.min(0, Math.max(W - w, left));
    top = h <= H ? (H - h) / 2 : Math.min(0, Math.max(H - h, top));
    V.tx = left - V.ox; V.ty = top - V.oy;
    vimg.style.transition = animate ? "transform .22s var(--ease)" : "none";
    vimg.style.transform = `translate(${left}px, ${top}px) scale(${V.z})`;
    viewer.classList.toggle("zoom", V.z > 1.01);
  }
  function vZoomAt(z, px, py, animate) {   // zoom to z keeping the point under (px, py) where it is
    z = Math.max(1, Math.min(6, z));
    const r = stage.getBoundingClientRect(), x = px - r.left, y = py - r.top;
    const cx = (x - V.ox - V.tx) / V.z, cy = (y - V.oy - V.ty) / V.z;
    V.z = z; V.tx = x - V.ox - cx * z; V.ty = y - V.oy - cy * z;
    vApply(animate);
  }
  function openViewer(src) {
    if (!src) return;
    Object.assign(V, { z: 1, tx: 0, ty: 0, pinch: null, pan: null });
    V.ptrs.clear();
    vimg.style.transform = ""; vimg.style.width = vimg.style.height = "";
    vimg.onload = () => { vLayout(); vApply(false); };
    vimg.onerror = () => { viewer.classList.add("hidden"); toast("图片加载失败"); };
    vimg.src = src;
    viewer.classList.remove("hidden", "zoom");
    if (vimg.complete && vimg.naturalWidth) { vLayout(); vApply(false); }
  }
  const vInside = (x, y) => { const b = vimg.getBoundingClientRect(); return x >= b.left && x <= b.right && y >= b.top && y <= b.bottom; };
  stage.addEventListener("pointerdown", (e) => {
    stage.setPointerCapture(e.pointerId);
    V.ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, t0: Date.now() });
    if (V.ptrs.size === 2) {
      const [a, b] = [...V.ptrs.values()];
      V.pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, z: V.z }; V.pan = null;
    } else if (V.ptrs.size === 1) V.pan = { x: e.clientX, y: e.clientY, tx: V.tx, ty: V.ty };
  });
  stage.addEventListener("pointermove", (e) => {
    const p = V.ptrs.get(e.pointerId); if (!p) return;
    p.x = e.clientX; p.y = e.clientY;
    if (V.pinch && V.ptrs.size >= 2) {
      const [a, b] = [...V.ptrs.values()];
      vZoomAt(V.pinch.z * Math.hypot(a.x - b.x, a.y - b.y) / V.pinch.d, (a.x + b.x) / 2, (a.y + b.y) / 2, false);
    } else if (V.pan && V.z > 1.01) {
      V.tx = V.pan.tx + (e.clientX - V.pan.x); V.ty = V.pan.ty + (e.clientY - V.pan.y);
      vApply(false);
    }
  });
  const vUp = (e) => {
    const p = V.ptrs.get(e.pointerId); if (!p) return;
    V.ptrs.delete(e.pointerId);
    if (V.ptrs.size < 2) V.pinch = null;
    if (V.ptrs.size === 1) { const q = [...V.ptrs.values()][0]; V.pan = { x: q.x, y: q.y, tx: V.tx, ty: V.ty }; return; }   // pinch -> drag
    V.pan = null;
    const moved = Math.hypot(e.clientX - p.x0, e.clientY - p.y0) > 10, quick = Date.now() - p.t0 < 350;
    if (e.type === "pointercancel" || moved || !quick) return;
    const now = Date.now();
    if (now - V.lastTap < 300) {   // double tap: zoom in where it landed, or back to the whole figure
      clearTimeout(V.tapT); V.lastTap = 0;
      if (V.z > 1.01) { V.z = 1; V.tx = V.ty = 0; vApply(true); } else vZoomAt(2.5, e.clientX, e.clientY, true);
      return;
    }
    V.lastTap = now;
    const x = e.clientX, y = e.clientY;
    V.tapT = setTimeout(() => { if (!vInside(x, y) && V.z <= 1.01) viewer.classList.add("hidden"); }, 300);   // tap beside it: close
  };
  stage.addEventListener("pointerup", vUp);
  stage.addEventListener("pointercancel", vUp);
  stage.addEventListener("wheel", (e) => { e.preventDefault(); vZoomAt(V.z * Math.exp(-e.deltaY / 300), e.clientX, e.clientY, false); }, { passive: false });
  addEventListener("resize", () => { if (!viewer.classList.contains("hidden")) { vLayout(); vApply(false); } });

  async function share(c) {
    try {
      if (plug("Share")) return await plug("Share").share({ title: c.title, text: c.title, url: c.arxiv_url, dialogTitle: "分享论文" });
      if (navigator.share) return await navigator.share({ title: c.title, url: c.arxiv_url });
      copyText(`${c.title}\n${c.arxiv_url}`);
    } catch { /* user cancelled */ }
  }
  // clipboard API needs HTTPS; over plain http (Tailscale IP) fall back to the old selection-copy
  function copyText(t) {
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(t).then(() => toast("链接已复制")).catch(() => legacyCopy(t)); return; }
    legacyCopy(t);
  }
  function legacyCopy(t) {
    const ta = document.createElement("textarea");
    ta.value = t; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;top:0;left:0;opacity:0";
    document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0, t.length);
    let ok = false; try { ok = document.execCommand("copy"); } catch { /* unsupported */ }
    ta.parentNode.removeChild(ta);
    toast(ok ? "链接已复制" : t, ok ? 1800 : 5000);
  }

  function openUrl(u) {
    if (plug("Browser")) plug("Browser").open({ url: u });
    else if (window.pywebview && window.pywebview.api && window.pywebview.api.open_url) window.pywebview.api.open_url(u);
    else window.open(u, "_blank", "noopener");
  }

  // ---------------------------------------------------------------- library
  let libKind = "like";
  async function loadLibrary() {
    const list = $("#lib-list");
    list.innerHTML = '<div class="empty">翻书中…</div>';
    try {
      const r = await api(`/api/library?kind=${libKind}`);
      ls.set("lib." + libKind, r.cards);
      renderLibrary(r.cards);
    } catch {
      renderLibrary(ls.get("lib." + libKind, []), true);
    }
  }
  function renderLibrary(cards, offline) {
    const list = $("#lib-list");
    if (!cards.length) {
      list.innerHTML = `<div class="empty">${offline ? "无法连接，且没有缓存" : { like: "还没有喜欢的论文", save: "还没有收藏", note: "还没有笔记", hidden: "没有标为不感兴趣的论文" }[libKind]}</div>`;
      return;
    }
    list.innerHTML = cards.map((c, i) => `
      <div class="lib-item" data-i="${i}">
        <div class="t"><span class="marks">${c.liked ? "♥" : ""}${c.saved ? "❘" : ""}</span>${esc(c.title)}</div>
        <div class="s">${esc(c.first_author)}${c.n_authors > 1 ? " et al." : ""} · ${esc(c.published)}${c.venue ? " · " + esc(c.venue) : ""} · ${esc(c.id)}</div>
        ${c.note ? `<div class="n">${esc(c.note)}</div>` : ""}
      </div>`).join("");
    $$(".lib-item", list).forEach((el) => el.addEventListener("click", () => {
      const c = cards[+el.dataset.i];
      openDetail(c);
      const links = $("#sheet-content .links");
      const mk = (label, fn) => { const b = document.createElement("button"); b.textContent = label; b.onclick = fn; links.appendChild(b); };
      if (libKind === "hidden") mk("恢复推荐", () => { sendEvent(c.id, "unhide"); closeSheet(); setTimeout(loadLibrary, 300); });
      else {
        mk(c.liked ? "取消喜欢" : "喜欢", () => { sendEvent(c.id, c.liked ? "unlike" : "like"); closeSheet(); setTimeout(loadLibrary, 300); });
        mk(c.saved ? "取消收藏" : "收藏", () => { sendEvent(c.id, c.saved ? "unsave" : "save"); closeSheet(); setTimeout(loadLibrary, 300); });
        mk("笔记", () => openNote(c));
      }
    }));
  }
  $("#lib-tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    libKind = b.dataset.k;
    $$("#lib-tabs button").forEach((x) => x.classList.toggle("on", x === b));
    loadLibrary();
  });
  $("#exp-go").addEventListener("click", async () => {
    const kind = $("#exp-kind").value, fmt = $("#exp-fmt").value;
    try {
      const r = await api(`/api/export?kind=${kind}&fmt=${fmt}`, { raw: true });
      const text = await r.text();
      const ext = { bibtex: "bib", md: "md", csv: "csv", json: "json" }[fmt];
      const name = `paperscroll-${kind}-${today()}.${ext}`;
      if (native && plug("Filesystem") && plug("Share")) {
        const w = await plug("Filesystem").writeFile({ path: name, data: text, directory: "CACHE", encoding: "utf8" });
        await plug("Share").share({ title: name, files: [w.uri], dialogTitle: "导出到…" });
      } else if (window.pywebview && window.pywebview.api && window.pywebview.api.save_file) {   // desktop app window
        if (await window.pywebview.api.save_file(name, text)) toast("已保存");
      } else {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
        a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      }
    } catch (e) { if (!/cancel/i.test(String(e))) toast("导出失败：" + (e.message || e)); }
  });

  // ---------------------------------------------------------------- settings
  let cats = [], catsLoaded = false;
  // ---------------------------------------------------------------- storage: what the library and caches take
  const fmtSize = (b) => (b >= 1e9 ? (b / 1e9).toFixed(2) + " GB" : b >= 1e6 ? Math.round(b / 1e6) + " MB" : Math.max(0, Math.round(b / 1e3)) + " KB");
  function renderStorage(r) {
    $("#s-storage").innerHTML = `<div class="row"><span>合计</span><b>${fmtSize(r.total)}</b></div>` + r.parts.map((p) =>
      `<div class="row"><span>${esc(p.label)}</span><b>${fmtSize(p.bytes)}${p.limit ? ` <small class="muted">/ 上限 ${fmtSize(p.limit)}</small>` : ""}</b></div>` +
      (p.note ? `<div class="muted small">${esc(p.note)}</div>` : "")).join("");
  }
  $("#s-clean")?.addEventListener("click", async (e) => {
    const b = e.currentTarget;
    if (!confirm("清理配图、全文缓存和 AI 对话？喜欢、收藏和有笔记的论文不受影响。")) return;
    b.disabled = true; b.textContent = "清理中…";
    try { const r = await api("/api/storage/clean", { method: "POST", timeout: 120000 }); renderStorage(r); toast("已清理"); }
    catch (err) { toast("清理失败：" + err.message); }
    finally { b.disabled = false; b.textContent = "清理缓存"; }
  });

  async function loadSettings() {
    try {
      const [p, s] = await Promise.all([api("/api/profile"), api("/api/status")]);
      $("#s-topic").value = p.topic; $("#s-keywords").value = p.keywords;
      renderPrefs($("#prefs"), p.prefs);
      learnVenues(s.venue_names);
      cats = s.categories.slice(); catsLoaded = true; renderCats();
      $("#s-window").value = String(s.window_days);
      renderStatus(s);
      renderAbout();
      api("/api/recsys").then(renderRecsys).catch(() => { $("#s-recsys").textContent = "—"; });
      renderKeys(s);
      api("/api/translate/info").then(renderTranslate).catch(() => { $("#s-tr-usage").textContent = "—"; });
      api("/api/storage").then(renderStorage).catch(() => { $("#s-storage").textContent = "—"; });
      loadAgents(false);
      if (!native && !phone) api("/api/connect").then(renderConnect).catch(() => {});
    } catch { $("#s-status").textContent = "无法连接"; }
    $("#s-server").value = server() || (native ? location.origin : DEFAULT_SERVER);
    $("#server-section").classList.toggle("hidden", !native);
    if (shell2) {   // the address lives in the app; changing it goes back to the setup page
      $("#s-server").readOnly = true;
      $("#s-save-server").textContent = "重新配对";
    }
  }
  // which keys are saved (last 4 characters) and how much of the OpenAlex budget is used
  function renderKeys(s) {
    const k = s.keys || {};
    for (const [id, v] of [["openalex", k.openalex], ["s2", k.s2], ["deepl", k.deepl], ["deepseek", k.deepseek]]) {
      const el = $("#k-" + id); if (!el) continue;
      el.innerHTML = v ? `<b>已保存</b> <code>${esc(v)}</code>` : "<span>未设置</span>";
      el.classList.toggle("on", !!v);
    }
    const u = s.openalex_usage; if (!u) return;
    const srv = u.server && (u.server.remaining || u.server.limit)
      ? `<br>OpenAlex 报告：剩余 ${esc(u.server.remaining ?? "?")}${u.server.limit ? ` / ${esc(u.server.limit)}` : ""}（${esc(u.server.at || "")}）` : "";
    $("#s-oa-usage").innerHTML = `今天已用 ${u.used} / ${u.cap} 次请求（每次补 ${u.papers_per_request} 篇）` +
      (u.has_key ? " · 使用你的 key" : " · 使用共享额度") + srv;
  }
  $("#s-oa-check").addEventListener("click", async () => {
    $("#s-oa-usage").textContent = "正在检查…";
    const typed = $("#s-oakey").value.trim();
    try {
      const r = await api("/api/openalex/check", { method: "POST", body: typed ? { key: typed } : {} });
      const st = await api("/api/status"); renderKeys(st);
      $("#s-oa-usage").innerHTML = (r.ok ? "key 可用<br>" : `<b>${esc(r.error)}</b><br>`) + $("#s-oa-usage").innerHTML;
    } catch (e) { $("#s-oa-usage").textContent = "检查失败：" + e.message; }
  });
  function renderStatus(s) {
    renderKeys(s);
    const j = s.job || {};
    const st = j.state === "running" ? "同步中 · " + esc(j.step) + " " + esc(j.ingest || "") + " " + esc(j.step === "embedding" ? j.embed : j.step === "Semantic Scholar" ? j.s2 : j.step === "OpenAlex" ? j.openalex : "")
      : j.state === "error" ? "出错 " + esc(j.last_error) + (j.retry_at ? ` · ${esc(j.retry_at.slice(11, 16))} 自动重试` : "") : "空闲";
    $("#s-status").innerHTML = `论文 ${s.papers.toLocaleString()} 篇 · 索引 ${s.indexed.toLocaleString()}<br>
      引用/出处补全：OpenAlex ${(s.oa_enriched || 0).toLocaleString()} · S2 ${s.s2_enriched.toLocaleString()}${j.openalex ? `<br>OpenAlex：${esc(j.openalex)}` : ""}<br>
      最新 ${esc((s.newest || "—").slice(0, 10))} · 上次同步 ${esc(j.last_sync || "—")}<br>
      每天 ${esc(s.sync_times.join(" / "))} 自动更新 · 状态 ${st}
      ${s.has_openalex_key ? "" : "<br>未设置 OpenAlex key：使用共享额度"}`;
  }
  // 手机连接: a QR code that pairs a phone with this computer (only shown in a desktop browser)
  function renderConnect(c) {
    const list = c.addresses || [];
    $("#connect-section").classList.toggle("hidden", false);
    const code = (c.pair && c.pair.code) || "";
    $("#c-code").textContent = code ? code.slice(0, 3) + " " + code.slice(3) : "—";
    renderTsWizard(c);
    if (!c.pair_url) {
      $("#c-qr").innerHTML = "";
      $("#c-list").innerHTML = `<p class="hint">没有可供手机连接的地址。请连接同一 Wi-Fi，或开启 Tailscale 远程访问。</p>`;
      return;
    }
    if (window.qrcode) {
      const q = window.qrcode(0, "M"); q.addData(c.pair_url); q.make();
      $("#c-qr").innerHTML = q.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
    }
    $("#c-list").innerHTML = list.map((a) => `<div class="addr"><code>${esc(a.url)}</code><span>${esc(a.how)}</span></div>`).join("");
    fetch("/download/PaperScroll.apk", { method: "HEAD" }).then((r) => {
      if (r.ok) $("#c-apk").innerHTML = ` · <a href="/download/PaperScroll.apk">本机下载</a>`;
    }).catch(() => {});
  }
  // 在外面也能用: Tailscale step by step. Buttons only in the desktop app's own window; elsewhere the steps are text.
  const TS_DL = { win32: "https://tailscale.com/download/windows", darwin: "https://tailscale.com/download/mac", linux: "https://tailscale.com/download/linux" };
  function renderTsWizard(c) {
    const host = $("#ts-wizard"); if (!host) return;
    const d = desk() && window.pywebview.api.tailscale_login ? window.pywebview.api : null;
    const done = [c.tailscale, c.tailscale_on, c.tailscale_serving];
    const n = done.filter(Boolean).length;
    const step = (i, title, ok, body) => `<li class="${ok ? "ok" : ""}"><b>${ok ? "✓" : i}</b><div><div class="ts-t">${title}</div>${ok ? "" : body}</div></li>`;
    const btn = (id, label, ghost) => d ? `<button class="btn small${ghost ? " ghost" : ""}" id="${id}">${label}</button>` : "";
    const state = c.tailscale_state === "NeedsLogin" ? "（未登录）" : c.tailscale_state === "Stopped" ? "（已停止）" : "";
    host.innerHTML = `<h3>远程访问 <span>Tailscale · ${n === 3 ? "已就绪" : `${n}/3`}</span></h3>
      <p class="hint">不在同一 Wi-Fi 时，通过 Tailscale 加密连接。电脑和手机需登录同一账号。</p>
      <ol class="ts-steps">
        ${step(1, "安装 Tailscale", done[0], `<p>${d ? "" : `下载：<a href="${TS_DL[c.os] || "https://tailscale.com/download"}" target="_blank" rel="noopener">${TS_DL[c.os] || "tailscale.com/download"}</a>`}</p>${btn("ts-dl", "下载 Tailscale")} ${btn("ts-re1", "重新检测", true)}`)}
        ${step(2, "登录 Tailscale" + state, done[1], `<p>${d ? "" : "在 Tailscale 应用中登录，或运行 <code>tailscale up</code>。"}</p>${btn("ts-login", "登录 Tailscale")} ${btn("ts-re2", "重新检测", true)}`)}
        ${step(3, "开启远程访问", done[2], `<p>${c.tailscale_taken ? "Tailscale 8766 端口已被其他程序占用。" : d ? "仅同一账号下的设备可以访问。" : `运行：<code>tailscale serve --bg --tcp=8766 tcp://127.0.0.1:${c.port}</code>`}</p>${c.tailscale_error ? `<p class="err">${esc(c.tailscale_error)}</p>` : ""}${c.tailscale_taken ? "" : btn("ts-serve", "开启")}`)}
        <li><b>4</b><div><div class="ts-t">手机安装 Tailscale 并登录同一账号</div>
          <p>iPhone / iPad：<a href="https://apps.apple.com/app/tailscale/id1470499037" target="_blank" rel="noopener">App Store</a> · 安卓：<a href="https://play.google.com/store/apps/details?id=com.tailscale.ipn" target="_blank" rel="noopener">Google Play</a>，或 <a href="https://pkgs.tailscale.com/stable/#android" target="_blank" rel="noopener">官方 APK</a></p></div></li>
        <li><b>5</b><div><div class="ts-t">手机重新扫码配对</div></div></li>
      </ol><p class="hint ts-msg" id="ts-msg"></p>`;
    if (!d) return;
    const refresh = async () => { renderConnect(await api("/api/connect")); };
    const msg = (t) => { const m = $("#ts-msg"); if (m) m.textContent = t; };
    $("#ts-dl")?.addEventListener("click", () => d.open_url(TS_DL[c.os] || "https://tailscale.com/download"));
    $("#ts-re1")?.addEventListener("click", refresh);
    $("#ts-re2")?.addEventListener("click", refresh);
    $("#ts-login")?.addEventListener("click", async () => {
      msg("正在启动 Tailscale 登录…");
      const r = await d.tailscale_login();
      if (!r.ok) { msg(r.error); return; }
      if (r.already) { msg("已经登录"); refresh(); return; }
      msg("已在浏览器打开登录页");
    });
    $("#ts-serve")?.addEventListener("click", async () => {
      msg("正在开启…");
      const r = await d.tailscale_enable();
      msg(r.result === "started" || r.result === "already" ? "已开启" : r.result === "taken" ? "8766 端口已被占用" : "开启失败：" + (r.error || r.result));
      refresh();
    });
  }

  $("#c-reset").addEventListener("click", async () => {
    if (!confirm("取消所有设备的配对？")) return;
    try { await api("/api/connect/reset", { method: "POST" }); toast("已重置，请重新扫码"); renderConnect(await api("/api/connect")); }
    catch (e) { toast("重置失败：" + e.message); }
  });
  // ---- AI tools installed on the computer (server/paperscroll/agents.py). Off by default: nothing is ever sent to a
  // model until the user turns it on here, and then only when they tap 解释 in the reader.
  let aiOn = false;
  async function loadAgents(refresh) {
    $("#s-agents").textContent = refresh ? "正在检测…" : "…";
    try { renderAgents(await api("/api/agents" + (refresh ? "?refresh=1" : ""), { timeout: 60000 })); }
    catch (e) { $("#s-agents").textContent = "检测失败：" + e.message; }
  }
  function agentState(p) {
    if (p.usable) return p.headless === "verified" ? '<b class="ok">可用</b>' : '<b class="ok">可用 · 实验</b>';
    if (p.signed_in === false) return p.kind === "api" ? '<b class="warn">key 无效</b>' : '<b class="warn">未登录</b>';
    return p.headless === "none" ? '<span class="muted">仅检测</span>' : '<span class="muted">不可用</span>';
  }
  // "本周已用 23%，12月3日 08:00 重置" from the windows the tool reports
  function usageText(u) {
    if (!u) return "";
    const win = (m) => (m >= 10000 ? "本周" : m >= 1440 ? `${Math.round(m / 1440)} 天内` : m >= 60 ? `${Math.round(m / 60)} 小时内` : `${m} 分钟内`);
    const when = (t) => { if (!t) return ""; const d = new Date(t * 1000); return `${d.getMonth() + 1}月${d.getDate()}日 ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
    const at = u.at ? new Date(u.at) : null;
    return "额度：" + u.windows.map((w) => `${win(w.minutes)}已用 ${w.used}%（剩 ${Math.max(0, Math.round(100 - w.used))}%${w.resets_at ? "，" + when(w.resets_at) + " 重置" : ""}）`).join("；") +
      (at && !isNaN(at) ? `<br><span class="muted">${esc(u.source || "")}，${at.getMonth() + 1}月${at.getDate()}日 ${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}</span>` : "");
  }
  function renderAgents(r) {
    // an API without a key is not "missing": its key box is right below the list
    const ps = r.providers || [], shown = ps.filter((p) => p.installed), missing = ps.filter((p) => !p.installed && p.kind !== "api");
    const usable = ps.filter((p) => p.usable);
    aiOn = !!r.enabled;
    $$("#s-ai-on button").forEach((b) => { b.classList.toggle("on", b.dataset.v === (aiOn ? "1" : "0")); b.disabled = !usable.length && b.dataset.v === "1"; });
    // the one tool that actually runs: the default if usable, else the first usable (agents.pick)
    const active = usable.find((p) => p.id === r.default) || usable[0];
    const activeModel = active && ((active.model_list || []).find((m) => m.id === active.model) || {}).name;
    const using = active ? `${esc(active.name)} · ${esc(activeModel || active.model || "工具默认模型")}` : "";
    $("#s-ai-why").innerHTML = !usable.length ? "<span>没有可用的 AI 工具，不能开启</span>"
      : aiOn ? `<b>已开启</b> · 当前使用 <b>${using}</b><br><span>只在你点「解释」时调用；换工具在下面「默认使用」，换模型在该工具的「模型」，AI 解释窗口顶部也能换</span>`
      : `<span>已关闭：不会调用任何模型</span><br><span>开启后将使用 ${using}</span>`;
    $("#s-agents").innerHTML = (shown.length ? shown.map((p) => {
      const ml = p.model_list || [];
      const sel = ml.length ? `<div class="row"><span>模型</span><select class="agent-model">${ml.map((m) =>
        `<option value="${esc(m.id)}" ${m.id === p.model ? "selected" : ""}>${esc(m.name)}${m.cheapest ? "（最省额度）" : ""}</option>`).join("")}</select></div>` : "";
      const isOn = active && p.id === active.id;
      return `<div class="agent${isOn ? " on" : ""}" data-id="${esc(p.id)}">
        <div><b>${esc(p.name)}</b> <span class="muted">${esc(p.vendor)}${p.version ? " · " + esc(p.version) : ""}</span> ${agentState(p)}
          ${isOn ? '<span class="agent-on">正在使用</span>' : p.usable ? '<span class="muted">· 未使用（在「默认使用」里选它）</span>' : ""}</div>
        ${sel}
        ${p.usable && p.usage ? `<div class="agent-usage">${usageText(p.usage)}</div>` : p.usable && (p.id === "codex" || p.id === "claude") ? '<div class="muted">额度：用过一次后显示</div>' : ""}
        ${p.note ? `<div class="muted">${esc(p.note)}</div>` : ""}
        ${p.usable ? `<div><button class="btn ghost small agent-test" ${aiOn ? "" : "disabled"}>测试连通</button><span class="agent-res muted">${aiOn ? "" : " 开启后才能测试（会用一点额度）"}</span></div>` : ""}
      </div>`;
    }).join("") : '<div class="agent">没检测到 AI 工具。要的是命令行版：Codex（npm i -g @openai/codex，或装 Codex 桌面版）、Claude Code、Gemini CLI（npm i -g @google/gemini-cli），或者本机模型 Ollama。装好后点「重新检测」。聊天网页和聊天客户端（ChatGPT、Gemini、豆包等）不能被调用。也可以在下面填 DeepSeek API key。</div>') +
      (missing.length ? `<div class="muted agent-missing">未检测到：${esc(missing.map((p) => p.name).join("、"))}</div>` : "");
    const dflt = usable.find((p) => p.id === r.default) ? r.default : "";
    $("#s-agent-default").innerHTML = (dflt ? "" : `<option value="">${usable.length ? `自动（${esc(usable[0].name)}）` : "—"}</option>`) +
      usable.map((p) => `<option value="${esc(p.id)}" ${p.id === dflt ? "selected" : ""}>${esc(p.name)}</option>`).join("");
    if (r.default && !dflt && usable.length) $("#s-ai-why").innerHTML += `<br><span>默认的 ${esc((ps.find((p) => p.id === r.default) || {}).name || r.default)} 不可用，暂时改用 ${esc(usable[0].name)}</span>`;
    $$("#s-agents .agent-test").forEach((b) => b.addEventListener("click", () => testAgent(b)));
  }
  $("#s-ai-on").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b || b.disabled) return;
    if (b.classList.contains("on")) return;
    $$("#s-ai-on button").forEach((x) => x.classList.toggle("on", x === b));
    saveAgents();
  });
  async function testAgent(btn) {
    const id = btn.closest(".agent").dataset.id, out = btn.nextElementSibling;
    btn.disabled = true; out.textContent = " 运行中…（第一次可能要半分钟以上）";
    try {
      const { job } = await api("/api/agents/test", { method: "POST", body: { provider: id } });
      for (;;) {
        await new Promise((res) => setTimeout(res, 2000));
        const j = await api("/api/agents/job/" + job);
        if (j.state === "running") { out.textContent = ` 运行中… ${Math.round(Date.now() / 1000 - j.started)} 秒`; continue; }
        const m = j.result && j.result.model;
        out.textContent = j.state === "done" ? ` ✓ ${j.result.seconds} 秒${m ? " · " + m : ""}` : " ✗ " + j.error;
        break;
      }
    } catch (e) { out.textContent = " ✗ " + e.message; }
    btn.disabled = false;
  }
  $("#s-agent-refresh").addEventListener("click", () => loadAgents(true));
  // AI settings save as they change: the switch, the default tool, each tool's model
  async function saveAgents() {
    const models = {};
    $$("#s-agents .agent").forEach((a) => { const s = $(".agent-model", a); if (s) models[a.dataset.id] = s.value; });
    const on = ($("#s-ai-on button.on") || {}).dataset?.v === "1";
    try {
      const body = { provider: $("#s-agent-default").value, models };
      if (on !== aiOn) body.enabled = on;
      renderAgents(await api("/api/agents/settings", { method: "PUT", body, timeout: 60000 }));
      window.psExplain?.refresh();
      if ("enabled" in body) api("/api/translate/info").then(renderTranslate).catch(() => {});   // may change who translates
      savedMark($("#s-agents"));
    } catch (e) { toast("保存失败：" + e.message); }
  }
  $("#s-agent-default").addEventListener("change", saveAgents);
  $("#s-agents").addEventListener("change", (e) => { if (e.target.closest(".agent-model")) saveAgents(); });

  function renderTranslate(t) {
    trActive = t.active;
    $("#s-tr-lang").innerHTML = Object.entries(t.langs).map(([k, v]) => `<option value="${esc(k)}" ${k === t.lang ? "selected" : ""}>${esc(v)}</option>`).join("");
    const u = t.usage;
    $("#s-tr-engine").value = t.engine || "auto";
    $("#s-tr-usage").textContent = t.active === "ai" ? "用设置里的 AI 工具翻译：每篇要等几秒到一分钟，使用你自己账号的额度"
      : t.active === "deepl" ? (u && u.limit ? `DeepL 本月已用 ${u.used.toLocaleString()} / ${u.limit.toLocaleString()} 字符（每篇约 1,500）` : "DeepL key 已设置")
      : t.engine === "ai" ? "AI 工具没有开启（见下方「AI 工具」）：翻译不可用"
      : t.engine === "deepl" ? "未设置 DeepL key：翻译不可用"
      : "未设置 DeepL key，也没有开启 AI 工具：翻译不可用";
  }
  function renderRecsys(r) {
    if (r.version === "v1") { $("#s-recsys").textContent = "当前使用旧版推荐（只用课题和喜欢）"; return; }
    const ints = r.interests || [];
    $("#s-recsys").innerHTML = (ints.length
      ? ints.map((x) => `· ${esc(x.label || "未命名")} <span class="muted">${x.papers} 篇</span>`).join("<br>")
      : "暂无足够的反馈") +
      `<br>已记录 ${esc(String(r.signals || 0))} 篇论文的反馈`;
  }
  // 关于与更新: the desktop app installs updates itself; phones and browsers show the computer's version
  const desk = () => (window.pywebview && window.pywebview.api && window.pywebview.api.check_update) ? window.pywebview.api : null;
  async function renderAbout() {
    try { $("#s-version").textContent = (await api("/api/ping")).version || "—"; } catch { /* offline */ }
    if (desk()) {
      $("#s-update").textContent = "点「检查更新」看看有没有新版本";
      $("#s-check-update").classList.remove("hidden");
    } else {
      $("#s-update").innerHTML = native || phone
        ? "随电脑端更新"
        : `新版本在 <a href="https://github.com/yanggoumao2/paperscroll/releases/latest" target="_blank" rel="noopener">GitHub Releases</a>`;
      $("#s-check-update").classList.add("hidden");
    }
    $("#s-do-update").classList.add("hidden");
  }
  $("#s-check-update").addEventListener("click", async () => {
    const d = desk(); if (!d) return;
    $("#s-update").textContent = "正在检查…";
    const r = await d.check_update();
    if (r.error) { $("#s-update").textContent = r.error; return; }
    if (!r.newer) { $("#s-update").textContent = `已经是最新版本（${r.current}）`; return; }
    $("#s-update").textContent = `有新版本 ${r.latest}（当前 ${r.current}）`;
    $("#s-do-update").classList.toggle("hidden", !r.can_install);
    if (!r.can_install) $("#s-update").innerHTML += `<br>请到 <a href="https://github.com/yanggoumao2/paperscroll/releases/latest" target="_blank" rel="noopener">GitHub</a> 下载`;
  });
  $("#s-do-update").addEventListener("click", async () => {
    const d = desk(); if (!d) return;
    $("#s-do-update").disabled = true;
    const tick = setInterval(async () => {
      const u = await d.update_progress();
      $("#s-update").textContent = u.state === "downloading" ? `正在下载 ${Math.round(u.progress * 100)}%`
        : u.state === "installing" ? "正在安装，完成后自动重启…" : "正在准备…";
    }, 500);
    const r = await d.update_now();
    if (!r.ok) { clearInterval(tick); $("#s-update").textContent = "更新没有完成：" + r.error; $("#s-do-update").disabled = false; }
  });

  $("#s-recsys-reset").addEventListener("click", async () => {
    if (!confirm("重置推荐系统学到的偏好？喜欢、收藏和笔记不受影响。")) return;
    try {
      await api("/api/recsys/reset", { method: "POST" });
      toast("已重置");
      api("/api/recsys").then(renderRecsys).catch(() => {});
      refreshFeed(true);
    } catch (e) { toast("重置失败：" + e.message); }
  });
  const CAT_EN = Object.fromEntries((window.ARXIV_CATS || []).flatMap((g) => g.items.map(([k, en]) => [k, en])));
  // a topic written from the categories alone (when the user leaves it empty)
  const topicFromCats = (cs) => [...new Set(cs.map((k) => CAT_EN[k]).filter(Boolean))].slice(0, 6).join("; ");
  // suggested topics for these categories: examples of the fields that overlap them most
  function topicSuggestions(cs) {
    const set = new Set(cs);
    return (window.ARXIV_FIELDS || []).map((f) => [f, f.cats.filter((k) => set.has(k)).length / f.cats.length])
      .filter(([, o]) => o > 0).sort((a, b) => b[1] - a[1]).slice(0, 3).flatMap(([f]) => f.ex);
  }
  function renderTopicSugg() {
    const host = $("#s-topic-sugg"); if (!host) return;
    const ex = [...new Set(topicSuggestions(cats))].slice(0, 12);
    host.innerHTML = ex.map((x) => `<button>${esc(x)}</button>`).join("") + `<button class="auto">按类目自动生成</button>`;
  }
  $("#s-topic-sugg").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    const t = $("#s-topic");
    if (b.classList.contains("auto")) t.value = topicFromCats(cats);
    else t.value = t.value.trim() ? t.value.trim() + "; " + b.textContent : b.textContent;
    saveProfile.now();
  });
  const CAT_NAMES = Object.fromEntries((window.ARXIV_CATS || []).flatMap((g) => g.items.map(([k, , zh]) => [k, zh])));
  const CONFS = new Set((window.ARXIV_CATS || []).flatMap((g) => g.items.filter(([, en]) => en === "Conference").map(([k]) => k)));
  // journals and conferences added by search (OpenAlex): name and type, sent along when the library is saved
  let venueMeta = {};
  let venueFields = null;   // OpenAlex fields and subfields, for the venue suggestions (read once)
  function learnVenues(map) {
    for (const [k, v] of Object.entries(map || {})) { CAT_NAMES[k] = v.name; if (v.type === "conference") CONFS.add(k); }
  }
  // the code shown next to a category: arXiv's own code, or the source for bioRxiv / medRxiv / journals / conferences
  const catCode = (k) => (k.startsWith("journal.") ? (CONFS.has(k) ? "会议" : "期刊") : { biorxiv: "bioRxiv", medrxiv: "medRxiv" }[k.split(".")[0]] || k);
  function renderCats() {
    renderTopicSugg();
    $("#s-cats").innerHTML = cats.map((c, i) => `<span class="chip"><b>${esc(catCode(c))}</b>${CAT_NAMES[c] ? `<span class="cn">${esc(CAT_NAMES[c])}</span>` : ""}<button data-i="${i}" aria-label="删除 ${esc(c)}">×</button></span>`).join("");
  }
  // the picker: preprint categories and journals / conferences on two tabs. A ticked row is highlighted; tapping it
  // again removes it. Every change is saved by itself (a moment later, so several taps make one save).
  const isVenue = (k) => k.startsWith("journal.");
  let pickTab = "pre";
  function openCatPicker() {
    if (!catsLoaded) { toast("正在读取设置"); return; }
    const FIELDS = window.ARXIV_FIELDS || [];
    const GROUPS = (window.ARXIV_CATS || []).map((g, gi) => ({ ...g, gi, venue: g.items.every(([k]) => isVenue(k)) }));
    const vmeta = new Map();   // venue code -> OpenAlex record, for venues from search or suggestions
    const mine = new Set(cats.filter(isVenue));   // followed venues, kept listed after an untick so it can be undone
    openSheet(`<h3>类目与来源</h3>
      <div class="seg cp-tabs"><button data-t="pre">预印本</button><button data-t="venue">期刊与会议</button></div>
      <div class="cp-pane" data-t="pre">
        <div class="cp-label">研究方向（整组选择）</div>
        <div class="ob-fields cp-fields" data-t="pre"></div>
        <input id="cp-q" placeholder="搜索：机器人 / robotics / cs.RO / 神经科学" autocomplete="off">
        <div class="cp-jump">${GROUPS.filter((g) => !g.venue).map((g) => `<button data-g="${g.gi}">${esc(g.zh)}</button>`).join("")}</div>
        <div id="cp-list" class="cat-picker"></div>
      </div>
      <div class="cp-pane" data-t="venue">
        <div class="cp-label">已关注</div>
        <div id="cp-mine" class="cat-picker"></div>
        <div class="cp-label">按学科推荐（OpenAlex 近三年统计）</div>
        <div class="cp-sf"><select id="cp-field" aria-label="学科大类"><option value="">学科大类</option></select><select id="cp-sub" aria-label="细分领域" disabled><option value="">细分领域</option></select></div>
        <div id="cp-sres" class="cat-picker"></div>
        <div class="cp-label">搜索期刊或会议</div>
        <div class="cp-venue"><input id="cp-vq" placeholder="例如 IEEE Transactions on Geoscience / SIGMOD" autocomplete="off"><button class="btn ghost small" id="cp-vgo">搜索</button></div>
        <div id="cp-vres" class="cat-picker"></div>
        <div class="cp-label">常用期刊与会议</div>
        <div class="ob-fields cp-fields" data-t="venue"></div>
        <div id="cp-vlist" class="cat-picker"></div>
      </div>
      <div class="cp-done"><span id="cp-n" class="muted"></span><button class="btn" id="cp-ok">完成</button></div>`);
    const root = $("#sheet-content");
    const fieldCats = (f, t) => f.cats.filter((k) => isVenue(k) === (t === "venue"));
    const fieldOn = (f, t) => { const cs = fieldCats(f, t); return cs.length > 0 && cs.every((k) => cats.includes(k)); };
    const item = (k, code, zh, en) => `<label class="cp-item"><input type="checkbox" value="${esc(k)}" ${cats.includes(k) ? "checked" : ""}>` +
      `<code>${esc(code)}</code><span class="zh">${esc(zh)}</span>${en ? `<span class="en">${esc(en)}</span>` : ""}</label>`;
    const venueRow = (v, note) => {
      const k = "journal." + v.id, tier = [v.ccf && "CCF-" + v.ccf, v.core && "CORE " + v.core].filter(Boolean).join(" · ");
      vmeta.set(k, v);
      return item(k, v.type === "conference" ? "会议" : "期刊", v.short && v.short !== v.name ? `${v.short} · ${v.name}` : v.name,
        [v.publisher, note(v), tier, v.oa ? "开放获取" : ""].filter(Boolean).join(" · "));
    };
    const drawFields = () => $$(".cp-fields", root).forEach((host) => {
      const t = host.dataset.t;
      host.innerHTML = FIELDS.map((f, i) => fieldCats(f, t).length
        ? `<button data-f="${i}" class="${fieldOn(f, t) ? "on" : ""}" aria-pressed="${fieldOn(f, t)}">${esc(f.name)}</button>` : "").join("");
    });
    const drawPre = () => {
      const q = $("#cp-q").value.trim().toLowerCase();
      $("#cp-list").innerHTML = GROUPS.filter((g) => !g.venue).map((g) => {
        const items = g.items.filter(([k, en, zh]) => !q || k.toLowerCase().includes(q) || en.toLowerCase().includes(q) || zh.includes(q));
        return items.length ? `<section id="cp-g${g.gi}"><h4>${esc(g.zh)}<span>${esc(g.en)}</span></h4>${items.map(([k, en, zh]) => item(k, catCode(k), zh, en)).join("")}</section>` : "";
      }).join("") || `<p class="empty">没有匹配的类目</p>`;
    };
    const drawVenues = () => {
      $("#cp-vlist").innerHTML = GROUPS.filter((g) => g.venue).map((g) =>
        `<section><h4>${esc(g.zh.replace(/^(会议与期刊|期刊) · /, ""))}</h4>${g.items.map(([k]) => item(k, catCode(k), CAT_NAMES[k] || k, "")).join("")}</section>`).join("");
    };
    const drawMine = () => {
      for (const k of cats) if (isVenue(k)) mine.add(k);
      $("#cp-mine").innerHTML = mine.size ? [...mine].map((k) => item(k, catCode(k), CAT_NAMES[k] || k, "")).join("")
        : `<p class="empty">还没有关注期刊或会议</p>`;
    };
    const count = () => {
      const v = cats.filter(isVenue).length;
      $("#cp-n").textContent = `预印本 ${cats.length - v} 个 · 期刊与会议 ${v} 个`;
    };
    // after any change: the same code may be listed twice (a suggestion and the common list), keep them in step
    const changed = () => {
      $$("input[type=checkbox]", root).forEach((x) => { x.checked = cats.includes(x.value); });
      drawFields(); count(); renderCats(); saveCatsSoon();
    };
    const add = (k) => {
      if (!cats.includes(k)) cats.push(k);
      const v = vmeta.get(k);
      if (v) { venueMeta[v.id] = { name: v.short || v.name, type: v.type }; learnVenues({ [k]: { name: v.short || v.name, type: v.type } }); }
    };
    const tab = (t) => {
      pickTab = t;
      $$(".cp-tabs button", root).forEach((b) => b.classList.toggle("on", b.dataset.t === t));
      $$(".cp-pane", root).forEach((p) => p.classList.toggle("hidden", p.dataset.t !== t));
      if (t === "venue") drawMine();
    };
    drawFields(); drawPre(); drawVenues(); count(); tab(pickTab);
    $(".cp-tabs", root).addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) tab(b.dataset.t); });
    $("#cp-q").addEventListener("input", drawPre);
    $(".cp-jump", root).addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      if ($("#cp-q").value) { $("#cp-q").value = ""; drawPre(); }
      $("#cp-g" + b.dataset.g)?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
    });
    // a field: tap to add all its categories, tap again to remove them (keeping those another selected field needs)
    root.addEventListener("click", (e) => {
      const b = e.target.closest(".cp-fields button"); if (!b) return;
      const t = b.closest(".cp-fields").dataset.t, f = FIELDS[+b.dataset.f], cs = fieldCats(f, t);
      if (fieldOn(f, t)) {
        const keep = new Set(FIELDS.filter((g) => g !== f && fieldOn(g, t)).flatMap((g) => fieldCats(g, t)));
        cats = cats.filter((k) => !cs.includes(k) || keep.has(k));
      } else cs.forEach(add);
      changed();
    });
    root.addEventListener("change", (e) => {
      const x = e.target; if (x.type !== "checkbox" || !x.value) return;
      if (x.checked) add(x.value); else cats = cats.filter((k) => k !== x.value);
      changed();
    });
    // any journal or conference in OpenAlex: the most active first
    const vres = $("#cp-vres");
    const vsearch = async () => {
      const q = $("#cp-vq").value.trim(); if (q.length < 2) return;
      vres.innerHTML = `<p class="empty">搜索中…</p>`;
      let found;
      try { found = (await api("/api/venues/search?q=" + encodeURIComponent(q), { timeout: 30000 })).items; }
      catch (err) { vres.innerHTML = `<p class="empty">搜索失败：${esc(err.message)}</p>`; return; }
      vres.innerHTML = found.length ? found.map((v) => venueRow(v, (x) => `近两年 ${x.recent} 篇`)).join("") : `<p class="empty">没有找到</p>`;
    };
    $("#cp-vgo").addEventListener("click", vsearch);
    $("#cp-vq").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); vsearch(); } });
    // the leading venues of a research field (OpenAlex's 26 fields / 252 subfields): the first ones ticked at once
    const SUGGEST_ON = 10;
    const sres = $("#cp-sres"), fSel = $("#cp-field"), sSel = $("#cp-sub");
    (async () => {
      try { venueFields = venueFields || (await api("/api/venues/fields", { timeout: 20000 })).fields; }
      catch { fSel.innerHTML = `<option value="">学科列表读取失败</option>`; return; }
      fSel.insertAdjacentHTML("beforeend", venueFields.map((f, i) => `<option value="${i}">${esc(f.zh)} · ${esc(f.en)}</option>`).join(""));
    })();
    fSel.addEventListener("change", () => {
      const f = venueFields && venueFields[+fSel.value];
      sSel.disabled = !f; sres.innerHTML = "";
      sSel.innerHTML = `<option value="">细分领域</option>` + (f ? f.subfields.map((s) => `<option value="${s.id}">${esc(s.zh)} · ${esc(s.en)}</option>`).join("") : "");
    });
    sSel.addEventListener("change", async () => {
      const id = sSel.value; if (!id) { sres.innerHTML = ""; return; }
      sres.innerHTML = `<p class="empty">正在统计…</p>`;
      let suggested;
      try { suggested = (await api("/api/venues/suggest?subfield=" + id, { timeout: 60000 })).items; }
      catch (err) { sres.innerHTML = `<p class="empty">读取失败：${esc(err.message)}</p>`; return; }
      if (sSel.value !== id) return;
      sres.innerHTML = suggested.length
        ? `<p class="hint">按该领域近三年被引论文所在的会议和期刊排序，已勾选前 ${SUGGEST_ON} 个</p>` +
          suggested.map((v) => venueRow(v, (x) => `该领域近三年 ${x.in_field} 篇`)).join("")
        : `<p class="empty">这个领域的数据不足</p>`;
      suggested.slice(0, SUGGEST_ON).forEach((v) => add("journal." + v.id));
      changed();
    });
    $("#cp-ok").addEventListener("click", () => { closeSheet(); saveCats(); });
  }
  $("#s-cat-pick").addEventListener("click", openCatPicker);
  $("#s-cats").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { cats.splice(+b.dataset.i, 1); renderCats(); saveCatsSoon(); } });

  // ---------------------------------------------------------------- settings save themselves
  // text after a short pause, choices at once; "已保存" shows briefly next to the section title
  const debounce = (fn, ms) => { let t; const d = (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; d.now = () => { clearTimeout(t); fn(); }; return d; };
  let feedStale = false;   // the topic or sources changed: the feed gets a new batch when it is shown next
  function savedMark(el) {
    const h = el && el.closest("section")?.querySelector("h2"); if (!h) return;
    h.classList.remove("saved"); void h.offsetWidth; h.classList.add("saved");
    clearTimeout(h._saved); h._saved = setTimeout(() => h.classList.remove("saved"), 1800);
  }
  async function putConfig(body, el) {
    try { const s = await api("/api/config", { method: "PUT", body }); savedMark(el); return s; }
    catch (e) { toast("保存失败：" + e.message); return null; }
  }
  const saveProfile = debounce(async () => {
    try {
      await api("/api/profile", { method: "PUT", body: { topic: $("#s-topic").value, keywords: $("#s-keywords").value, prefs: readPrefs($("#prefs")) } });
      feedStale = true; savedMark($("#s-topic"));
    } catch (e) { toast("保存失败：" + e.message); }
  }, 800);
  $("#s-topic").addEventListener("input", saveProfile);
  $("#s-keywords").addEventListener("input", saveProfile);
  $("#prefs").addEventListener("click", (e) => { if (e.target.closest(".seg button")) saveProfile.now(); });
  let savedCats = "";
  async function saveCats() {
    if (!catsLoaded) return;
    const key = JSON.stringify([cats, $("#s-window").value]);
    if (key === savedCats) return;
    if (!cats.length) { toast("至少保留一个类目"); return; }
    const s = await putConfig({ categories: cats, window_days: +$("#s-window").value, venues: venueMeta }, $("#s-cats"));
    if (s) { savedCats = key; feedStale = true; renderStatus(s); }
  }
  const saveCatsSoon = debounce(saveCats, 1200);
  $("#s-window").addEventListener("change", saveCats);
  // API keys: saved when the field is left with something in it; the field then shows the saved key's last digits
  for (const [sel, name] of [["#s-oakey", "openalex_api_key"], ["#s-s2key", "s2_api_key"], ["#s-deepl", "deepl_api_key"], ["#s-dskey", "deepseek_api_key"]]) {
    $(sel).addEventListener("change", async () => {
      const v = $(sel).value.trim(); if (!v) return;
      const s = await putConfig({ [name]: v }, $(sel));
      if (!s) return;
      $(sel).value = ""; renderKeys(s);
      if (name === "deepl_api_key") { state.cards.forEach((c) => { c._tr = null; }); api("/api/translate/info").then(renderTranslate).catch(() => {}); }
      if (name === "deepseek_api_key") loadAgents(true);
    });
  }
  $("#s-tr-engine").addEventListener("change", async () => {
    if (!(await putConfig({ translate_engine: $("#s-tr-engine").value }, $("#s-tr-engine")))) return;
    api("/api/translate/info").then(renderTranslate).catch(() => {});
  });
  $("#s-tr-lang").addEventListener("change", async () => {
    if (!(await putConfig({ translate_lang: $("#s-tr-lang").value }, $("#s-tr-lang")))) return;
    state.cards.forEach((c) => { c._tr = null; });
  });
  $("#s-sync").addEventListener("click", async () => { const r = await api("/api/sync", { method: "POST" }); toast(r.started ? "已开始同步" : "已经在同步了"); setTimeout(loadSettings, 800); });
  $("#s-reset-seen").addEventListener("click", async () => { await api("/api/reset_seen", { method: "POST" }); toast("已重置"); refreshFeed(true); });
  $("#s-save-server").addEventListener("click", () => {
    if (shell2) { location.href = "paperscroll://reset"; return; }
    const v = ($("#s-server").value.trim() || DEFAULT_SERVER).replace(/\/$/, "");
    ls.set("server", v);
    if (!bundled && v !== location.origin) { location.href = v + "/"; return; }   // the UI lives on the PC: go there
    toast("已保存"); refreshFeed(true); loadSettings();
  });
  $("#s-density").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; reading.density = b.dataset.v; ls.set("density", reading.density); applyReading(); rerenderCards(); });
  $("#s-theme").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; reading.theme = b.dataset.v; ls.set("theme", reading.theme); applyReading(); });
  $("#s-font").addEventListener("input", (e) => { reading.font = +e.target.value; ls.set("font", reading.font); applyReading(); requestAnimationFrame(refitAll); $("#s-font-v").textContent = reading.font + "px"; });

  // ---------------------------------------------------------------- 风向 (field trends: trends.py)
  // What the user's field publishes next to what the feed showed them, in plain words. Computed on the computer in
  // the background; while it runs only the status line changes (re-drawing the page would close an open picker).
  let trTimer = null, trShown = "";
  const catZh = (c) => { for (const g of window.ARXIV_CATS || []) for (const it of g.items) if (it[0] === c) return it[2]; return ""; };
  const trPct = (x) => (x == null ? "—" : x > 0 && x < 0.005 ? "不到 0.5%" : (x * 100).toFixed(x < 0.1 ? 1 : 0) + "%");
  const trField = (c) => `${esc(c)}${catZh(c) ? " " + esc(catZh(c)) : ""}`;
  async function loadTrends() {
    clearTimeout(trTimer);
    const body = $("#tr-body");
    let r;
    try { r = await api("/api/trends", { timeout: 40000 }); }
    catch { if (!trShown) body.innerHTML = '<div class="empty">连不上电脑，稍后再试</div>'; return; }
    const res = r.result, st = r.status, running = st.state === "running";
    const sel = $("#tr-scope");
    if (document.activeElement !== sel) {   // never rebuild the picker while it is open
      sel.innerHTML = `<option value="">跟随我的阅读</option>` + r.options.map((o) => `<option value="${esc(o.cat)}">${trField(o.cat)}</option>`).join("");
      sel.value = r.scope || "";
    }
    const d = res ? new Date(res.computed_at) : null;
    $("#tr-sub").innerHTML = running ? `正在整理${r.scope ? " " + trField(r.scope) + " 的" : ""}方向，大约一两分钟…`
      : res ? `${trField(res.scope)} · ${res.n} 篇论文 · ${d.getMonth() + 1} 月 ${d.getDate()} 日更新` : "";
    const key = res ? res.scope + res.computed_at : running ? "running" : "none:" + (st.error || "");
    if (key !== trShown) {
      trShown = key;
      try { body.innerHTML = trBody(res, st, r.options.length); bindTrends(); }
      catch (e) { body.innerHTML = `<div class="empty">这一页显示出错了：${esc(String((e && e.message) || e))}</div>`; }
    }
    if (running && $("#view-trends").classList.contains("active")) trTimer = setTimeout(loadTrends, 4000);
  }
  function trBody(res, st, nOptions) {
    if (!res) {
      if (st.state === "running") return '<div class="empty">正在整理你所在领域的方向…</div>';
      if (st.state === "error") return `<div class="empty">暂时整理不出来：${esc(st.error || "")}</div>`;
      return `<div class="empty">${nOptions ? "第一次整理会在下次同步后自动进行" : "论文还不够多，同步完成后会自动整理"}</div>`;
    }
    const yours = (x) => (res.seen ? x.seen / res.seen : 0);
    const fine = res.coarse.flatMap((c) => c.fine);
    const has = (x, f) => x.flags.indexOf(f) >= 0;
    const both = (x) => has(x, "blind") && has(x, "rising");
    const plenty = (x) => has(x, "over") || (res.judge && x.exposure >= 1);   // already in your feed a lot: not news
    const missed = fine.filter((x) => !plenty(x) && ((res.judge && has(x, "blind")) || has(x, "rising")))
      .sort((a, b) => both(b) - both(a) || b.share - a.share).slice(0, 4);
    const over = res.judge ? fine.filter((x) => has(x, "over")) : [];
    const say = (x) => {
      const bits = [`占领域论文的 ${trPct(x.share)}`];
      if (res.judge) bits.push(yours(x) < 0.005 ? "你的推荐里几乎没有" : `你的推荐里占 ${trPct(yours(x))}`);
      if (has(x, "rising")) bits.push(`最近一个月比之前多了 ${Math.round((x.growth - 1) * 100)}%`);
      return bits.join("，") + "。";
    };
    const tag = (x) => (has(x, "rising") ? '<span class="tr-tag up">正在升温</span>' : '<span class="tr-tag">你很少看到</span>');
    const papers = (x) => (x.papers.length ? `<div class="tr-from">可以从这几篇开始：</div><ol class="tr-papers">${x.papers.map((p) =>
      `<li data-pid="${esc(p.id)}">${esc(p.title)}${p.survey ? ' <span class="tr-kind">综述</span>' : ""}</li>`).join("")}</ol>` : "");
    const maxShare = Math.max(...res.coarse.map((c) => c.share));
    return `
      <p class="tr-lead">把 <b>${trField(res.scope)}</b> 领域近几个月的论文，和推荐给你的论文放在一起比一比。</p>
      ${missed.length ? `<h2 class="tr-h2">${res.judge ? "你可能错过的方向" : "正在升温的方向"}</h2>
        ${missed.map((x) => `<div class="tr-card"><div class="tr-ch"><b>${esc(x.name)}</b>${tag(x)}</div><p>${say(x)}</p>${papers(x)}</div>`).join("")}` : ""}
      ${over.length ? `<h2 class="tr-h2">你看得比较多的方向</h2>
        ${over.map((x) => `<div class="tr-card slim"><b>${esc(x.name)}</b><p>领域里占 ${trPct(x.share)}，你的推荐里占 ${trPct(yours(x))}。</p></div>`).join("")}` : ""}
      ${res.judge ? "" : '<p class="tr-lead">你刚开始用，推荐给你的论文还不多；多刷一阵后，这里会告诉你哪些方向你可能错过了。</p>'}
      <details class="tr-all"><summary>领域全貌 · ${res.coarse.length} 个大方向</summary>
        ${res.coarse.map((c) => `<div class="tr-row"><span class="tr-rn">${esc(c.name)}${has(c, "rising") ? ' <i class="tr-up">↑</i>' : has(c, "falling") ? ' <i class="tr-down">↓</i>' : ""}</span>
          <span class="tr-meter"><i style="width:${(c.share / maxShare) * 100}%"></i></span><span class="tr-rp">${trPct(c.share)}</span></div>`).join("")}
      </details>
      <p class="tr-foot">按这个领域的全部论文统计，每周自动更新。这些方向的论文也会偶尔以「领域风向」卡片出现在推荐里。</p>`;
  }
  function bindTrends() {
    $$("#tr-body [data-pid]").forEach((li) => li.addEventListener("click", async () => {
      try { openDetail(await api("/api/paper/" + encodeURIComponent(li.dataset.pid))); } catch { toast("打不开这篇论文"); }
    }));
  }
  $("#tr-scope").addEventListener("change", async (e) => {
    e.target.blur();
    try { await api("/api/trends/refresh", { method: "POST", body: { scope: e.target.value || null } }); } catch { toast("连不上电脑"); }
    loadTrends();
  });

  // ---------------------------------------------------------------- navigation
  function showView(v) {
    $$(".view").forEach((x) => x.classList.toggle("active", x.id === "view-" + v));
    $$(".tabbar button").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
    if (v !== "feed") leaveCurrent();
    else if (feedStale) { feedStale = false; refreshFeed(true); }   // the topic or sources changed in settings
    else requestAnimationFrame(refitAll);
    if (v === "library") loadLibrary();
    if (v === "trends") loadTrends();
    if (v === "settings") loadSettings();
  }
  $(".tabbar").addEventListener("click", (e) => { const b = e.target.closest("button[data-view]"); if (b) showView(b.dataset.view); });
  $("#side-connect").addEventListener("click", () => { showView("settings"); setTimeout(() => $("#connect-section").scrollIntoView({ behavior: "smooth" }), 300); });
  if (native || phone) $("#side-connect").classList.add("hidden");

  // keyboard (computer): up/down page through papers, letters act on the current one
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
    if (e.target.closest && e.target.closest("input, textarea, select, [contenteditable]")) return;
    if (!viewer.classList.contains("hidden") || !$("#sheet").classList.contains("hidden")) {
      if (e.key === "Escape") { viewer.classList.add("hidden"); closeSheet(); }
      return;
    }
    if (!$("#view-feed").classList.contains("active")) return;
    const h = feedEl.clientHeight; if (!h) return;
    const i = Math.round(feedEl.scrollTop / h);
    const go = (d) => { e.preventDefault(); feedEl.scrollTo({ top: Math.max(0, i + d) * h, behavior: reduceMotion ? "auto" : "smooth" }); };
    const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (k === "ArrowDown" || k === "PageDown" || k === "j" || (k === " " && !e.shiftKey)) return go(1);
    if (k === "ArrowUp" || k === "PageUp" || k === "k" || (k === " " && e.shiftKey)) return go(-1);
    if (k === "r") { e.preventDefault(); $("#btn-refresh").click(); return; }
    const el = $$(".card", feedEl)[i]; if (!el || el.classList.contains("skeleton")) return;
    const c = state.cards.find((x) => x.id === el.dataset.id); if (!c) return;
    const acts = { l: "like", s: "save", n: "note", p: "pdf", x: "hide" };
    if (acts[k]) { e.preventDefault(); act(acts[k], c, $(`.actions [data-act="${acts[k]}"]`, el), el); }
    else if (k === "Enter") { e.preventDefault(); engage(c, "read"); openDetail(c); }
  });
  if (plug("App")) plug("App").addListener("backButton", () => {
    if (!viewer.classList.contains("hidden")) viewer.classList.add("hidden");
    else if (window.psReader && window.psReader.back()) { /* reader handled it */ }
    else if (!$("#sheet").classList.contains("hidden")) closeSheet();
    else if (!$("#view-feed").classList.contains("active")) showView("feed");
    else plug("App").minimizeApp();
  });

  // ---------------------------------------------------------------- boot
  const EXAMPLES = ["bimanual manipulation, diffusion policy", "vision-language-action models", "video generation, controllability",
    "LLM reasoning with reinforcement learning", "sim-to-real robot learning", "3D gaussian splatting"];
  async function boot() {
    applyReading();
    renderCount(false);
    state.pin = new URLSearchParams(location.search).get("p");
    // the page is up: the start-up screen gives way to the feed's own loading card; the first batch is asked
    // for right away, together with the profile, instead of one after the other
    window.psSplashDone?.();
    window.psNativeReady?.();   // in case the bridge was not up yet when the start-up screen was drawn
    feedEl.innerHTML = skeletonHTML(true); waitHints();
    state.prefetch = api("/api/feed", { method: "POST", body: { n: 6, pin: state.pin }, timeout: 40000 });
    state.prefetch.catch(() => {});   // handled where it is used
    let profile = null;
    try { profile = await api("/api/profile", { timeout: 10000 }); } catch { /* offline: fall through to cached feed */ }
    if (profile && !profile.topic) {
      state.prefetch = null; feedEl.innerHTML = "";
      renderPrefs($("#o-prefs"), profile.prefs);
      const FIELDS = window.ARXIV_FIELDS || [];
      const picked = new Set();
      const drawExamples = () => {
        const ex = picked.size ? [...picked].flatMap((i) => FIELDS[i].ex) : EXAMPLES;
        $("#ob-examples").innerHTML = ex.map((x) => `<button>${esc(x)}</button>`).join("");
        $("#o-topic").placeholder = picked.size ? `例如：${ex[0]}` : "robot manipulation, especially VLA models and diffusion policies for bimanual tasks";
        const sparse = [...picked].filter((i) => FIELDS[i].sparse).map((i) => FIELDS[i].name);
        $("#ob-note").textContent = sparse.length ? `${sparse.join("、")}：预印本来源有限，论文数量会少一些` : "";
        $("#ob-note").classList.toggle("hidden", !sparse.length);
      };
      $("#ob-fields").innerHTML = FIELDS.map((f, i) => `<button data-i="${i}">${esc(f.name)}</button>`).join("");
      $("#ob-fields").onclick = (e) => {
        const b = e.target.closest("button"); if (!b) return;
        const i = +b.dataset.i;
        picked.has(i) ? picked.delete(i) : picked.add(i);
        b.classList.toggle("on", picked.has(i));
        drawExamples();
      };
      drawExamples();
      $("#ob-examples").onclick = (e) => {
        const b = e.target.closest("button"); if (!b) return;
        const t = $("#o-topic"); t.value = t.value.trim() ? t.value.trim() + "; " + b.textContent : b.textContent;
      };
      $("#onboard").classList.remove("hidden");
      $("#o-go").onclick = async () => {
        let topic = $("#o-topic").value.trim();
        let categories = null;
        if (picked.size) {   // the field decides which arXiv categories are synced (before the first sync starts)
          categories = [...new Set([...picked].flatMap((i) => FIELDS[i].cats))];
          await api("/api/config", { method: "PUT", body: { categories } });
        }
        if (!topic) {        // nothing written: start from the categories, the feed then learns from what you like
          const cs = categories || (await api("/api/status")).categories;
          topic = topicFromCats(cs);
        }
        await api("/api/profile", { method: "PUT", body: { topic, keywords: $("#o-keywords").value, prefs: readPrefs($("#o-prefs")) } });
        $("#onboard").classList.add("hidden");
        loadMore();
      };
      return;
    }
    loadMore();
    checkUpdate();
    flushPending();
    setInterval(flushPending, 60000);
    const toConnect = () => { if (location.hash === "#connect") { showView("settings"); setTimeout(() => $("#connect-section").scrollIntoView(), 300); } };
    toConnect(); addEventListener("hashchange", toConnect);
    keepTokenForHomeScreen();
  }
  // iPhone/iPad: an app added to the Home Screen does not share Safari's cookies, so the address it is added
  // with has to carry the token (the server turns ?t= back into a cookie and removes it from the address)
  async function keepTokenForHomeScreen() {
    const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
    if (!ios || standalone || native) return;
    try {
      const { token } = await api("/api/session");
      const u = new URL(location.href); u.searchParams.set("t", token);
      history.replaceState(history.state, "", u.pathname + u.search + u.hash);
    } catch { /* not paired or offline */ }
  }
  // The keyboard must not cover the field being typed in. The Android app shrinks the page above the keyboard
  // (MainActivity.fitKeyboard); where only the visual viewport shrinks (browsers, older app versions), --kb lifts
  // bottom sheets and pop-ups by the keyboard's height. Either way the field is then scrolled into view.
  if (window.visualViewport) {
    const vv = window.visualViewport;
    const kb = () => document.documentElement.style.setProperty("--kb", Math.max(0, Math.round(window.innerHeight - vv.height - vv.offsetTop)) + "px");
    vv.addEventListener("resize", kb); vv.addEventListener("scroll", kb);
  }
  document.addEventListener("focusin", (e) => {
    const el = e.target;
    if (!el.matches || !el.matches("textarea, input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=button])")) return;
    setTimeout(() => { if (document.activeElement === el) el.scrollIntoView({ block: "center", behavior: "smooth" }); }, 400);
  });
  // shared with reader.js (全文精读)
  window.psApp = { $, $$, api, abs, esc, toast, openUrl, openViewer, trError, langAttr, ls, trHint, trInfo, TR_WAIT };
  setTimeout(() => trInfo().catch(() => {}), 4000);   // know early whether the slow AI tool translates
  boot();
})();
