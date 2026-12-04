/* 全文精读: the whole paper inside the app.
 *
 * arXiv's HTML version (rewritten by the server, see server/paperscroll/fulltext.py) is set like the rest of the
 * app: our fonts, justified paragraphs with paragraph-level line breaks on phones (justify.js), formulas with KaTeX
 * (the MathML from arXiv stays as the fallback), figures that open full screen, citations and footnotes that open
 * in a small card instead of jumping away, a table of contents and the reading position kept per paper.
 * Nothing translates on a tap: a tap selects a sentence; 译 选中内容 translates the selection, a heading's 译 the section (DeepL).
 * Papers without an HTML version open as PDF pages (pdf.js), where selected text can be translated as everywhere.
 */
(() => {
  "use strict";
  const A = window.psApp;
  if (!A) return;
  const { $, $$, api, abs, esc, toast, openUrl, openViewer, trError, langAttr, ls } = A;
  const R = $("#reader");
  const scroller = $(".rd-scroll", R), docEl = $(".rd-doc", R), pop = $(".rd-pop", R), tocEl = $(".rd-toc", R), bar = $(".rd-prog i", R);
  const phoneMQ = matchMedia("(max-width: 600px)");
  let hyph = (s) => s;
  try { if (window.createHyphenator && window.hyphenationPatternsEnUs) hyph = window.createHyphenator(window.hyphenationPatternsEnUs, { hyphenChar: "­", minWordLength: 6 }); } catch { /* optional */ }
  const MACROS = { "\\bm": "\\boldsymbol{#1}", "\\mathbbm": "\\mathbb{#1}", "\\bbm": "\\mathbb{#1}", "\\textsc": "\\text{#1}",
    "\\operatornamewithlimits": "\\operatorname*{#1}", "\\nicefrac": "{#1}/{#2}", "\\dif": "\\mathrm{d}", "\\coloneqq": "\\mathrel{:=}" };

  let cur = null, doc = null, io = null, mode = "html", saveT = 0;

  // KaTeX (formulas) is 300 KB: fetched the first time a paper is opened, not with every start of the app
  let katexP = null;
  function loadKatex() {
    if (window.katex) return Promise.resolve();
    if (!katexP) katexP = new Promise((done) => {
      const v = window.PS_V && !/^__/.test(window.PS_V) ? "?v=" + window.PS_V : "";
      const l = document.createElement("link");
      l.rel = "stylesheet"; l.href = abs("/vendor/katex/katex.min.css") + v; document.head.appendChild(l);
      const sc = document.createElement("script");
      sc.src = abs("/vendor/katex/katex.min.js") + v; sc.onload = done; sc.onerror = () => { katexP = null; done(); };
      document.head.appendChild(sc);
    });
    return katexP;
  }

  // ---------------------------------------------------------------- open / close
  async function open(c, want) {
    cur = c; mode = want || "html";
    R.classList.remove("hidden");
    window.psExplain?.refresh();   // AI may have been switched on or off in settings
    $(".rd-title", R).textContent = c.title;
    tocEl.classList.add("hidden"); hidePop();
    docEl.className = "rd-doc"; docEl.innerHTML = `<div class="rd-wait">正在取全文…</div>`;
    pageNo.classList.add("hidden");
    scroller.scrollTop = 0;
    if (mode === "pdf") return openPdf(c);
    let d;
    const kp = loadKatex();   // in parallel with the text
    try { d = await api(`/api/fulltext/${c.id}`, { timeout: 90000 }); }
    catch (e) {
      if (cur !== c) return;
      docEl.innerHTML = `<div class="rd-wait">全文加载失败：${esc(e.message)}<br><button class="rd-btn" data-retry>再试一次</button> <button class="rd-btn" data-pdf>看 PDF</button></div>`;
      return;
    }
    if (cur !== c) return;
    if (d.source === "pdf") { mode = "pdf"; c._noHtml = true; toast("已切换到 PDF", 2200); return openPdf(c); }
    if (d.source === "external") {   // bioRxiv / medRxiv without a Europe PMC copy, closed-access journal papers
      c._noHtml = true; mode = "external";
      const why = /^(biorxiv|medrxiv)$/.test(c.source || "")
        ? `暂无全文：${c.source === "biorxiv" ? "bioRxiv" : "medRxiv"} 不提供全文下载，Europe PMC 尚未收录。`
        : "暂无开放获取的全文。";
      docEl.className = "rd-doc ext"; updateBar();
      docEl.innerHTML = `<div class="rd-wait">${esc(why)}<br>
        <button class="rd-btn" data-open-page>在浏览器打开原文</button></div>`;
      return;
    }
    await kp;
    if (cur !== c) return;
    render(c, d);
  }
  function close() {
    saveProgress();
    R.classList.add("hidden");
    io && io.disconnect(); io = null;
    if (pdfState) { try { pdfState.doc.destroy(); } catch { /* already gone */ } pdfState = null; }
    docEl.innerHTML = ""; cur = null; doc = null;
    pageNo.classList.add("hidden");
  }
  const isOpen = () => !R.classList.contains("hidden");

  // ---------------------------------------------------------------- HTML version
  function render(c, d) {
    doc = d; mode = "html";
    docEl.className = "rd-doc html";
    const authors = (c.authors || []).slice(0, 12).map(esc).join(", ") + ((c.authors || []).length > 12 ? " …" : "");
    const origin = d.source === "epmc"
      ? `${esc(c.doi ? "DOI " + c.doi : c.id)} · ${esc(c.venue || c.primary || "")} · 全文来自 Europe PMC（出版社提供的 XML）`
      : `arXiv:${esc(c.id)} · ${esc(c.primary || "")} · 由作者的 LaTeX 转换（arXiv HTML）`;
    docEl.innerHTML = `<header class="rd-head">
        <div class="kicker">${origin}</div>
        <h1 lang="en">${esc(c.title)}</h1><p class="rd-authors">${authors}</p>
        <p class="rd-hint">点按选中整句 · 长按选词 · 标题旁「译」翻译整节</p></header>
      <div class="rd-body" lang="en">${d.html}</div>`;
    const body = $(".rd-body", docEl);
    // images from this computer; equation numbers; translate buttons on section headings
    for (const img of $$("img", body)) {
      img.src = abs(img.getAttribute("src"));
      img.addEventListener("error", () => {   // arXiv was slow once: ask the computer again a moment later
        if (img._retry) return; img._retry = true;
        setTimeout(() => { img.src = img.src.split("?")[0] + "?r=1"; }, 1500);
      });
    }
    for (const eq of $$(".eq[data-tag]", body)) if (eq.dataset.tag) eq.insertAdjacentHTML("beforeend", `<span class="eqn">${esc(eq.dataset.tag)}</span>`);
    for (const h of $$("section > .h", body)) if (!h.closest("#bib, .ltx_bibliography") && !/^references$/i.test(h.textContent.trim())) h.insertAdjacentHTML("beforeend", ` <button class="tr-sec" aria-label="翻译本节">译</button>`);
    let pi = 0;   // paragraphs without an id get p<index>: the AI explanation refers to them by it (server/paperscroll/ai.py)
    for (const p of $$("p", body)) if (!p.closest("figcaption, td, th, li")) { hyphenate(p); p.classList.add("tp"); if (!p.id) p.id = "p" + pi; pi++; }
    buildToc(d.toc || []);
    // formulas and line breaks are done section by section as they come near, so opening stays fast
    io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { io.unobserve(e.target); prepare(e.target); } }),
      { root: scroller, rootMargin: "1500px 0px" });
    for (const s of chunks(body)) io.observe(s);
    const pos = ls.get("rd." + c.id, null);
    if (pos && pos.m === "html") requestAnimationFrame(() => { restoreTo(pos); });
    requestAnimationFrame(pageNoSoon);
  }
  // blocks prepared on their own: every child of the body or of a section that is not itself a section
  // (paragraphs, formulas, figures, headings), in document order
  function chunks(body) {
    return [body, ...$$("section", body)].flatMap((s) => [...s.children].filter((x) => x.tagName !== "SECTION"));
  }
  function prepare(block) {
    const all = (sel) => (block.matches(sel) ? [block] : []).concat($$(sel, block));
    for (const m of all(".m, .eq")) renderMath(m);
    if (phoneMQ.matches && window.psJustify) for (const p of all("p.tp")) if (!p.querySelector("br")) window.psJustify.apply(p);
  }
  function renderMath(el) {
    if (el._k || !window.katex) return;
    el._k = true;
    const tex = el.dataset.tex; if (!tex) return;
    const disp = el.classList.contains("eq") || el.classList.contains("md"), tag = disp ? $(".eqn", el) : null;
    const box = document.createElement("span");
    try {
      window.katex.render(tex, box, { displayMode: disp, throwOnError: true, strict: false, trust: false, macros: { ...MACROS }, output: "html" });
    } catch { return; }   // keep arXiv's MathML
    if (disp) box.className = "eqf";   // the formula scrolls sideways if wider than the screen; the number keeps its place
    el.textContent = ""; el.appendChild(box);
    if (tag) el.appendChild(tag);
    el.classList.add("k");
    if (disp) fitEquation(box);
  }
  // a display formula wider than the column is set smaller until it fits (down to 65%); beyond that it scrolls
  function fitEquation(box) {
    const over = box.scrollWidth / Math.max(1, box.clientWidth);
    if (over <= 1.01) return;
    const scale = Math.max(0.65, 0.98 / over);
    box.style.fontSize = (scale * 100).toFixed(1) + "%";
    if (box.scrollWidth > box.clientWidth + 1) box.classList.add("wide");
  }
  function hyphenate(el) {
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, { acceptNode: (n) => (n.parentElement.closest(".m, code, a.ext, .rt") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT) });
    const nodes = []; for (let n; (n = w.nextNode());) nodes.push(n);
    for (const n of nodes) n.data = hyph(n.data);
  }

  // ---------------------------------------------------------------- table of contents, progress
  function buildToc(toc) {
    // each entry with 问: a question to AI about that part (explain.js openChat)
    $(".rd-toclist", tocEl).innerHTML = toc.length
      ? toc.map((t) => `<div class="toc-row"><a href="#${esc(t.id)}" class="t${t.page ? Math.min(t.level + 1, 3) : t.level}"${t.page ? ` data-page="${t.page}" data-y="${t.y || 0}"` : ""}>${esc(t.title)}${t.page ? `<span class="toc-pg">${t.page}</span>` : ""}</a>`
        + `<button class="toc-ask" data-key="${esc(t.page ? "pg" + t.page : t.id)}" data-title="${esc(t.title)}" aria-label="就这部分问 AI">问</button></div>`).join("")
      : `<p class="muted">这篇没有章节目录</p>`;
  }
  // the contents: the HTML version's, or the PDF's worked out the first time they are asked for
  function ensureToc() {
    if (mode === "pdf") {
      const st = pdfState; if (!st) return Promise.resolve([]);
      if (!st.toc) {
        $(".rd-toclist", tocEl).innerHTML = `<p class="muted">正在整理目录…</p>`;
        st.toc = pdfToc(st).then((t) => { if (pdfState === st) buildToc(t); return t; }, () => { if (pdfState === st) buildToc([]); return []; });
      }
      return st.toc;
    }
    return Promise.resolve((doc && doc.toc) || []);
  }
  $(".rd-tocbtn", R).addEventListener("click", () => { tocEl.classList.toggle("hidden"); ensureToc(); });
  tocEl.addEventListener("click", (e) => {
    const ask = e.target.closest(".toc-ask");
    if (ask) { tocEl.classList.add("hidden"); window.psExplain?.openChat(ask.dataset.key, ask.dataset.title); return; }
    const a = e.target.closest("a"); if (!a) { if (e.target === tocEl) tocEl.classList.add("hidden"); return; }
    e.preventDefault(); tocEl.classList.add("hidden");
    if (a.dataset.page) return jumpPdf(+a.dataset.page, +a.dataset.y || 0);
    jump(a.getAttribute("href").slice(1));
  });
  // a place in the PDF: page n, y as a fraction of the page from its top
  function jumpPdf(n, y) {
    const d = pdfState && pdfState.pages[n - 1]; if (!d) return;
    const r = d.getBoundingClientRect();
    scroller.scrollTo({ top: r.top - scroller.getBoundingClientRect().top + scroller.scrollTop + Math.max(0, y * r.height - 12) });
  }
  // The PDF's own bookmarks when it has them (LaTeX with hyperref, most publishers); otherwise its headings, found
  // in the text: a short line that starts with a section number (1, 2.3, IV., B.) or is Abstract / References / …,
  // set no smaller than the body text.
  async function pdfToc(st) {
    const out = [], pdf = st.doc;
    const yOf = async (pi, y) => {
      if (y == null) return 0;
      try { const v = (await pdf.getPage(pi)).view; return Math.min(1, Math.max(0, (v[3] - y) / (v[3] - v[1]))); } catch { return 0; }
    };
    try {
      const walk = async (nodes, lv) => {
        for (const n of nodes || []) {
          if (out.length >= 300) return;
          try {
            let dest = n.dest;
            if (typeof dest === "string") dest = await pdf.getDestination(dest);
            if (Array.isArray(dest) && dest[0] != null) {
              const pi = (typeof dest[0] === "object" ? await pdf.getPageIndex(dest[0]) : dest[0]) + 1;
              const y = dest[1] && dest[1].name === "XYZ" ? dest[3] : dest[1] && /^FitH/.test(dest[1].name) ? dest[2] : null;
              out.push({ id: "pg" + pi, title: String(n.title || "").trim(), level: lv, page: pi, y: await yOf(pi, y) });
            }
          } catch { /* a broken bookmark */ }
          await walk(n.items, lv + 1);
        }
      };
      await walk(await pdf.getOutline(), 1);
    } catch { /* no outline */ }
    if (out.filter((t) => t.title).length >= 2) return out.filter((t) => t.title);
    const found = [], seen = new Set(), N = Math.min(pdf.numPages, 60);
    const named = /^(abstract|references|bibliography|acknowledge?ments?|appendix|appendices|conclusions?|related work|introduction|supplementary material)\b/i;
    const numbered = /^(?:(\d{1,2}(?:\.\d{1,2}){0,2})\.?|([IVX]{1,6})\.|([A-H])[.)])\s+([A-Z][^]{2,90})$/;
    for (let pi = 1; pi <= N; pi++) {
      if (pdfState !== st) return [];
      let tc, view;
      try { const page = await pdf.getPage(pi); view = page.view; tc = await page.getTextContent(); } catch { continue; }
      const lines = [];
      let L = null;
      for (const it of tc.items) {
        if (typeof it.str !== "string") continue;
        const size = Math.hypot(it.transform[2], it.transform[3]) || it.height || 0, y = it.transform[5];
        if (!L || Math.abs(y - L.y) > 0.5 * Math.max(size, L.size)) { L = { t: "", y, size, n: 0 }; lines.push(L); }
        L.t += it.str; L.n += it.str.length; L.size = Math.max(L.size, size);
        if (it.hasEOL) L = null;
      }
      const sizes = lines.filter((l) => l.n > 30).map((l) => l.size).sort((a, b) => a - b);
      const body = sizes[sizes.length >> 1] || 0;
      for (const l of lines) {
        const t = l.t.replace(/\s+/g, " ").trim();
        if (t.length < 3 || t.length > 90 || (body && l.size < body * 0.97)) continue;
        let lv = 0, key = "";
        const m = t.match(numbered);
        if (m && !/[.:;,]$/.test(t) && (m[4].match(/[A-Za-z]/g) || []).length >= 3 && m[4].split(" ").length <= 12) {
          key = m[1] || m[2] || m[3]; lv = m[1] ? m[1].split(".").length : m[2] ? 1 : 2;
          if (m[1] && +m[1].split(".")[0] > 30) continue;
        } else if (named.test(t) && !/[.:;,]$/.test(t) && t.split(" ").length <= 4 && (l.size > body * 1.02 || /^[A-Z\s]+$/.test(t) || t.length < 25)) {
          key = t.toLowerCase(); lv = 1;
        } else continue;
        if (seen.has(key)) continue;
        seen.add(key);
        found.push({ id: "pg" + pi, title: t, level: lv, page: pi, y: Math.min(1, Math.max(0, (view[3] - l.y - l.size) / (view[3] - view[1]))) });
        if (found.length >= 200) break;
      }
    }
    return found;
  }

  // the page number, bottom right: PDF pages; the HTML version has no pages, so screens
  const pageNo = document.createElement("div");
  pageNo.className = "rd-pageno hidden";
  R.appendChild(pageNo);
  let pnRaf = 0;
  function showPageNo() {
    pnRaf = 0;
    if (!cur || mode === "external") { pageNo.classList.add("hidden"); return; }
    let t = "";
    if (mode === "pdf") { if (pdfState) t = `${currentPage()} / ${pdfState.pages.length} 页`; }
    else if ($(".rd-body", docEl)) {
      const h = scroller.clientHeight || 1, n = Math.max(1, Math.ceil(scroller.scrollHeight / h));
      t = `第 ${Math.min(n, Math.floor((scroller.scrollTop + h * 0.5) / h) + 1)} / ${n} 屏`;
    }
    pageNo.textContent = t;
    pageNo.classList.toggle("hidden", !t);
  }
  const pageNoSoon = () => { if (!pnRaf) pnRaf = requestAnimationFrame(showPageNo); };
  function jump(id) {
    const t = docEl.querySelector(`[id="${CSS.escape(id)}"]`); if (!t) return;
    prepareUpTo(t);
    scroller.scrollTo({ top: t.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop - 12 });
    t.classList.add("flash"); setTimeout(() => t.classList.remove("flash"), 1400);
  }
  // jumping far ahead: lay out everything above the target first so the position does not move afterwards
  function prepareUpTo(t) {
    if (!io) return;
    for (const s of chunks($(".rd-body", docEl) || docEl)) {
      if (s.compareDocumentPosition(t) & Node.DOCUMENT_POSITION_FOLLOWING || s.contains(t)) { io.unobserve(s); prepare(s); }
    }
  }
  scroller.addEventListener("scroll", () => {
    const max = scroller.scrollHeight - scroller.clientHeight;
    bar.style.width = (max > 0 ? (100 * scroller.scrollTop) / max : 0).toFixed(1) + "%";
    clearTimeout(saveT); saveT = setTimeout(saveProgress, 600);
    pageNoSoon();
  }, { passive: true });
  function saveProgress() {
    if (!cur) return;
    if (mode === "pdf") { if (pdfState) ls.set("rd." + cur.id, { m: "pdf", page: currentPage() }); return; }
    // the paragraph at the top of the screen, so a different width or font size still lands in the right place
    const top = scroller.getBoundingClientRect().top + 8;
    const p = $$(".rd-body [id]", docEl).find((x) => x.getBoundingClientRect().bottom > top && x.id);
    if (p) ls.set("rd." + cur.id, { m: "html", id: p.id });
  }
  function restoreTo(pos) { if (pos.id) jump(pos.id); }

  // ---------------------------------------------------------------- taps: references, footnotes, figures, paragraphs
  // A selection stays inside the paragraph where the long-press began (home), whichever end the reader drags past
  // it: a handle pulled past the paragraph must not take in the title, a heading or a figure. Checked once the
  // finger rests (not while it moves). The handles themselves send no pointer events, so home stays put while
  // they are dragged.
  let home = null, clampT = 0;
  docEl.addEventListener("pointerdown", (e) => { home = e.target.closest?.(".rd-body p.tp") || null; }, true);
  document.addEventListener("selectionchange", () => {
    clearTimeout(clampT);
    clampT = setTimeout(() => {
      const s = document.getSelection();
      if (!s || s.isCollapsed || !s.rangeCount || !home || !home.isConnected) return;   // the stray end may be anywhere (top bar too)
      const r = s.getRangeAt(0), p = document.createRange(); p.selectNodeContents(home);
      if (!r.intersectsNode(home)) return;                       // a new selection elsewhere: not ours to change
      const startOut = r.compareBoundaryPoints(Range.START_TO_START, p) < 0, endOut = r.compareBoundaryPoints(Range.END_TO_END, p) > 0;
      if (!startOut && !endOut) return;
      const st = startOut ? [p.startContainer, p.startOffset] : [r.startContainer, r.startOffset];
      const en = endOut ? [p.endContainer, p.endOffset] : [r.endContainer, r.endOffset];
      const back = s.anchorNode === r.endContainer && s.anchorOffset === r.endOffset && !(s.focusNode === r.endContainer && s.focusOffset === r.endOffset);
      try {
        if (back) s.setBaseAndExtent(en[0], en[1], st[0], st[1]); else s.setBaseAndExtent(st[0], st[1], en[0], en[1]);
      } catch { /* leave it */ }
    }, 250);
  });
  let downAt = 0, downSel = false, selAt = 0;
  const selNow = () => { const s = document.getSelection && document.getSelection(); return !!(s && !s.isCollapsed); };
  document.addEventListener("selectionchange", () => { if (selNow()) selAt = Date.now(); });
  docEl.addEventListener("pointerdown", () => { downAt = Date.now(); downSel = selNow(); }, true);
  docEl.addEventListener("click", (e) => {
    if (selNow() || downSel || Date.now() - downAt > 450 || Date.now() - selAt < 600) return;   // selecting, not tapping
    const t = e.target;
    if (t.closest("[data-retry]")) return open(cur);
    if (t.closest("[data-pdf]")) return open(cur, "pdf");
    const sec = t.closest(".tr-sec"); if (sec) { e.stopPropagation(); return translateSection(sec.closest("section"), sec); }
    const a = t.closest("a");
    if (a && a.classList.contains("ext")) { e.preventDefault(); return openUrl(a.href); }
    if (a && a.classList.contains("fn")) { e.preventDefault(); return showPop(`<div class="pop-k">脚注</div>${doc.notes[+a.dataset.fn] || ""}`, a); }
    if (a && a.classList.contains("ref")) { e.preventDefault(); return showRef(a); }
    const img = t.closest("figure.fig img"); if (img) return openViewer(img.src);
    const eq = t.closest(".rd-body .eq"); if (eq && window.psExplain && window.psExplain.formula(eq)) return;   // AI 解释 this formula
    const ptr = t.closest(".p-tr"); if (ptr) return ptr.classList.add("hidden");   // a paragraph's translation folds away; tapping text never translates
    const p = t.closest("p.tp"); if (p && window.psExplain) window.psExplain.tapSentence(p, e.clientX, e.clientY);   // a tap selects that sentence
    const pg = t.closest(".pdf-page"); if (pg && window.psExplain) window.psExplain.tapPdf(pg, e.clientX, e.clientY);   // a tap takes that paragraph
  });
  function showRef(a) {
    const id = decodeURIComponent(a.getAttribute("href").slice(1));
    const t = docEl.querySelector(`[id="${CSS.escape(id)}"]`);
    if (!t) return;
    if (t.matches("li")) return showPop(`<div class="pop-k">参考文献</div>${t.innerHTML}<div class="pop-acts">${searchLink(t)}</div>`, a);
    const fig = t.closest("figure, .eq, .thm, .proof");
    if (fig) {   // a figure, table, equation or theorem: show it here, with a way to go there
      const clone = fig.cloneNode(true); clone.removeAttribute("id"); $$("[id]", clone).forEach((x) => x.removeAttribute("id"));
      showPop("", a); pop.querySelector(".pop-body").appendChild(clone);
      pop.querySelector(".pop-body").insertAdjacentHTML("beforeend", `<div class="pop-acts"><button class="rd-btn" data-go="${esc(fig.id || id)}">跳到原处</button></div>`);
      $$(".m, .eq", clone).forEach((m) => { m._k = false; renderMath(m); });
      return;
    }
    jump(id);
  }
  function searchLink(li) {
    const text = li.textContent.replace(/\s+/g, " ").replace(/^\S+\s/, "").trim().slice(0, 200);
    return `<button class="rd-btn" data-q="${esc(text)}">在 Google Scholar 查这篇</button>`;
  }
  function showPop(html, anchor) {
    pop.innerHTML = `<button class="pop-x" aria-label="关闭">×</button><div class="pop-body">${html}</div>`;
    $$(".pop-body .m, .pop-body .eq", pop).forEach((m) => { m._k = false; renderMath(m); });
    pop.classList.remove("hidden");
  }
  function hidePop() { pop.classList.add("hidden"); pop.innerHTML = ""; window.psExplain?.cleared(); }
  pop.addEventListener("click", (e) => {
    if (e.target.closest(".pop-x")) return hidePop();
    const go = e.target.closest("[data-go]"); if (go) { hidePop(); return jump(go.dataset.go); }
    const q = e.target.closest("[data-q]"); if (q) return openUrl("https://scholar.google.com/scholar?q=" + encodeURIComponent(q.dataset.q));
    const a = e.target.closest("a"); if (a && a.classList.contains("ext")) { e.preventDefault(); openUrl(a.href); }
    if (a && a.classList.contains("ref")) { e.preventDefault(); showRef(a); }
  });

  // ---------------------------------------------------------------- translation
  // A paragraph goes to DeepL as XML: formulas, citations and footnote marks become <x i="n"/> and come back
  // untouched; emphasis stays as <em>/<b>. The translation appears under the paragraph; tapping toggles it.
  function source(p) {   // the paragraph before justify.js split it into lines
    if (p._jsrc != null) { const d = document.createElement("p"); d.innerHTML = p._jsrc; return d; }
    return p;
  }
  function toXml(node, keep) {
    let s = "";
    for (const n of node.childNodes) {
      if (n.nodeType === 3) { s += n.data.replace(/­/g, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); continue; }
      if (n.nodeType !== 1) continue;
      if (n.matches(".m, a.ref, a.fn, code, sup, sub, .jhy")) {
        if (n.matches(".jhy")) continue;
        keep.push(n.cloneNode(true)); s += `<x i="${keep.length - 1}"/>`; continue;
      }
      if (n.matches("em, i")) { s += "<em>" + toXml(n, keep) + "</em>"; continue; }
      if (n.matches("b, strong")) { s += "<b>" + toXml(n, keep) + "</b>"; continue; }
      s += toXml(n, keep);
    }
    return s;
  }
  function fromXml(xml, keep, L) {
    const div = document.createElement("div");
    div.className = "p-tr"; div.setAttribute("lang", L);
    const tpl = document.createElement("template");
    tpl.innerHTML = xml.replace(/<x\s+i="(\d+)"\s*\/?>(?:<\/x>)?/g, '<span data-x="$1"></span>');
    for (const el of [...tpl.content.querySelectorAll("*")]) {
      if (el.matches("span[data-x]")) { const k = keep[+el.dataset.x]; el.replaceWith(k ? k.cloneNode(true) : ""); }
      else if (!el.matches("em, b")) el.replaceWith(...el.childNodes);
    }
    div.appendChild(tpl.content);
    $$(".m", div).forEach((m) => { m._k = false; renderMath(m); });
    return div;
  }
  async function translateSection(sec, btn) {
    if (!sec) return;
    if (btn.classList.contains("busy")) { toast(A.trHint(), 2400); return; }
    // body paragraphs and list items (contribution bullets); not captions or table cells
    const ps = $$("p.tp, li > p", sec).filter((p) => !p.closest("figcaption, td, th") && !(p.nextElementSibling && p.nextElementSibling.classList.contains("p-tr")));
    if (!ps.length) { $$(".p-tr", sec).forEach((x) => x.classList.remove("hidden")); return; }
    btn.classList.add("busy"); btn.textContent = "翻译中";
    // a status line under the heading: who is translating, how far it got, or what went wrong
    const st = document.createElement("div");
    st.className = "tr-status";
    btn.closest(".h").after(st);
    let done = 0, failed = null;
    const show = () => { st.textContent = `${A.trHint().replace(/…$/, "")}（${done} / ${ps.length} 段）`; };
    show();
    A.trInfo().then(show).catch(() => {});
    // small batches, a few at a time: each shows as soon as it is back (the AI tool runs them side by side)
    const batches = [];
    for (let i = 0; i < ps.length; i += 4) batches.push(ps.slice(i, i + 4));
    const one = async (part) => {
      const keeps = part.map(() => []);
      const texts = part.map((p, k) => toXml(source(p), keeps[k]));
      const r = await api("/api/translate", { method: "POST", body: { texts, xml: true }, timeout: A.TR_WAIT });
      part.forEach((p, k) => p.after(fromXml(r.texts[k], keeps[k], langAttr(r.lang))));
      done += part.length; show();
    };
    let next = 0;
    const worker = async () => {
      while (next < batches.length && !failed) {
        try { await one(batches[next++]); } catch (e) { failed = failed || e; }
      }
    };
    await Promise.all([worker(), worker(), worker()]);
    btn.classList.remove("busy"); btn.textContent = "译";
    if (failed) {
      st.classList.add("err");
      st.textContent = `翻译没有完成（${done} / ${ps.length} 段），再点「译」继续`;
      trError(failed);
      setTimeout(() => st.remove(), 8000);
    } else st.remove();
  }

  // ---------------------------------------------------------------- PDF (papers without an HTML version)
  let pdfState = null;
  async function openPdf(c) {
    mode = "pdf";
    docEl.className = "rd-doc pdf";
    docEl.innerHTML = `<div class="rd-wait">正在取 PDF…</div>`;
    let pdfjs;
    try {
      pdfjs = await import(abs("/vendor/pdfjs/pdf.min.mjs"));
      pdfjs.GlobalWorkerOptions.workerSrc = abs("/vendor/pdfjs/pdf.worker.min.mjs");
    } catch (e) { docEl.innerHTML = `<div class="rd-wait">这台设备打不开内置 PDF 阅读器<br><button class="rd-btn" data-ext>用浏览器打开 PDF</button></div>`; return; }
    let pdf;
    try { pdf = await pdfjs.getDocument({ url: abs(`/api/ft/pdf/${c.id}`), withCredentials: true }).promise; }
    catch (e) { if (cur === c) docEl.innerHTML = `<div class="rd-wait">取 PDF 失败<br><button class="rd-btn" data-retry-pdf>再试一次</button></div>`; return; }
    if (cur !== c) { pdf.destroy(); return; }
    pdfState = { doc: pdf, pdfjs, zoom: 1, pages: [], toc: null };
    $(".rd-toclist", tocEl).innerHTML = "";
    docEl.innerHTML = `<div class="rd-hint pdf-hint">PDF 版 · 双指缩放 · 点按选中整段可翻译${window.psExplain?.on() ? "或 AI 解释" : ""} · 长按选词</div><div class="pdf-pages"></div>`;
    const wrap = $(".pdf-pages", docEl);
    const first = await pdf.getPage(1);
    const vp1 = first.getViewport({ scale: 1 });
    for (let i = 1; i <= pdf.numPages; i++) {
      const d = document.createElement("div");
      d.className = "pdf-page"; d.dataset.n = i; d.id = "pg" + i;   // AI 解释 refers to a page by this id (ai.py)
      d.style.aspectRatio = `${vp1.width} / ${vp1.height}`;
      wrap.appendChild(d); pdfState.pages.push(d);
    }
    // pages are drawn as they come near and dropped again far away: a phone cannot keep 30 page bitmaps
    io = new IntersectionObserver((es) => es.forEach((e) => {
      if (pinch) return;   // mid-pinch the scaled pages cross the margin: drawing then would stall the gesture
      if (e.isIntersecting) drawPage(e.target);
      else if (e.target._z) { e.target._z = 0; e.target.replaceChildren(); }
    }), { root: scroller, rootMargin: "1600px 0px" });
    pdfState.pages.forEach((d) => io.observe(d));
    const pos = ls.get("rd." + c.id, null);
    if (pos && pos.m === "pdf" && pos.page > 1) requestAnimationFrame(() => pdfState.pages[pos.page - 1]?.scrollIntoView());
    requestAnimationFrame(pageNoSoon);
  }
  async function drawPage(d) {
    const st = pdfState; if (!st) return;
    const z = st.zoom;
    if (d._z === z) return; d._z = z;
    const page = await st.doc.getPage(+d.dataset.n);
    if (pdfState !== st || d._z !== z) return;
    const w = d.clientWidth, vp0 = page.getViewport({ scale: 1 }), scale = w / vp0.width, vp = page.getViewport({ scale });
    d.style.aspectRatio = `${vp0.width} / ${vp0.height}`;
    const dpr = Math.min(window.devicePixelRatio || 1, 2) * Math.min(1, 2.2 / z);   // zoomed pages: fewer pixels per CSS px
    const canvas = document.createElement("canvas");
    canvas.width = Math.floor(vp.width * dpr); canvas.height = Math.floor(vp.height * dpr);
    await page.render({ canvasContext: canvas.getContext("2d"), viewport: vp, transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : null }).promise;
    if (pdfState !== st || d._z !== z) return;
    const tl = document.createElement("div");
    tl.className = "textLayer";
    d.style.setProperty("--scale-factor", scale);
    d.replaceChildren(canvas, tl);
    try { await new st.pdfjs.TextLayer({ textContentSource: page.streamTextContent(), container: tl, viewport: vp }).render(); }
    catch { return; /* text layer is optional */ }
    if (pdfState !== st || d._z !== z) return;
    try { paraLayout(d, tl); } catch { d._paras = []; }
    d.dispatchEvent(new Event("ps-pdfpage", { bubbles: true }));   // explain.js draws its marks on this page again
  }
  // A PDF page's text as paragraphs, so a tap can take a whole paragraph (译 / AI 解释) as in the HTML version.
  // pdf.js gives a span per run of text. Spans become lines (each column on its own on two-column pages), lines
  // become paragraphs where the gap, the font size or the left edge changes, or a line stops short. Positions are
  // fractions of the page, so they hold at any zoom. d._paras[k] = { text, parts: [{ s, a, b, line, r }], lines };
  // each span gets data-pp = k. The numbering is the same every time the page is drawn: AI 解释 keeps it (range).
  function paraLayout(d, tl) {
    const pr = d.getBoundingClientRect(), W = pr.width, H = pr.height;
    d._paras = [];
    if (!W || !H) return;
    const sp = [];
    for (const s of tl.querySelectorAll("span:not(.markedContent)")) {
      const t = s.textContent; if (!t || !t.trim() || /rotate/.test(s.style.transform || "")) continue;
      const r = s.getBoundingClientRect(); if (!r.width || !r.height) continue;
      sp.push({ s, t, x0: (r.left - pr.left) / W, x1: (r.right - pr.left) / W, y0: (r.top - pr.top) / H, y1: (r.bottom - pr.top) / H });
    }
    if (!sp.length) return;
    const med = (a) => { const b = [...a].sort((x, y) => x - y); return b[b.length >> 1] || 0; };
    const hm = med(sp.map((x) => x.y1 - x.y0)) || 0.01;
    sp.forEach((x) => { if (x.y1 - x.y0 > 3 * hm) x.skip = true; });   // tall runs: vertical margin text, big symbols
    const live = sp.filter((x) => !x.skip);
    // lines across the whole page first: on a two-column page almost none of them runs across the middle
    const group = (list) => {
      const out = [];
      for (const x of [...list].sort((a, b) => (a.y0 + a.y1) - (b.y0 + b.y1))) {
        const yc = (x.y0 + x.y1) / 2, L = out[out.length - 1];
        if (L && Math.abs(yc - L.yc) < 0.45 * Math.max(hm, L.h)) { L.items.push(x); L.y0 = Math.min(L.y0, x.y0); L.y1 = Math.max(L.y1, x.y1); }
        else out.push({ items: [x], yc, y0: x.y0, y1: x.y1, h: x.y1 - x.y0 });
      }
      for (const L of out) { L.items.sort((a, b) => a.x0 - b.x0); L.x0 = L.items[0].x0; L.x1 = Math.max(...L.items.map((i) => i.x1)); L.h = L.y1 - L.y0; }
      return out;
    };
    const all = group(live);
    const cross = all.filter((L) => L.items.some((i) => i.x0 < 0.49 && i.x1 > 0.51)).length;
    const right = all.filter((L) => L.items.some((i) => i.x0 > 0.5)).length;
    const two = all.length > 6 && cross < 0.3 * all.length && right > 0.25 * all.length;
    const col = (x) => (!two ? 0 : x.x1 <= 0.53 ? 1 : x.x0 >= 0.47 ? 2 : 0);
    const cols = two ? [0, 1, 2].map((c) => group(live.filter((x) => col(x) === c))) : [all];
    let lines;
    if (two) {   // full-width text above the columns, the left column, the right column, full-width text below
      const top = Math.min(...[...cols[1], ...cols[2]].map((L) => L.y0), 1);
      const above = cols[0].filter((L) => L.y0 < top), below = cols[0].filter((L) => L.y0 >= top);
      lines = [above, cols[1], cols[2], below].flatMap((g, gi) => g.map((L) => ({ ...L, g: gi })));
    } else lines = all.map((L) => ({ ...L, g: 0 }));
    const edge = {};
    for (const g of new Set(lines.map((L) => L.g))) {
      const ls = lines.filter((L) => L.g === g);
      edge[g] = [med(ls.map((L) => L.x0)), med(ls.map((L) => L.x1))];
    }
    const text = (L) => {
      let t = "";
      L.items.forEach((i, k) => {
        const p = L.items[k - 1];
        if (p && i.x0 - p.x1 > 0.12 * L.h && !/\s$/.test(t) && !/^\s/.test(i.t)) t += " ";
        i.a = t.length; t += i.t; i.b = t.length;
      });
      return t;
    };
    let P = null, prev = null;
    const BULLET = /^\s*([•·▪◦‣∙–—-]|\(?\d{1,2}[.)]|\([a-z]{1,3}\)|[a-z][.)])\s/;
    lines.forEach((L) => {
      const [x0, x1] = edge[L.g], t = text(L);
      // a small run on a line of its own inside a paragraph (a sub- or superscript, a footnote mark) belongs to it
      const small = prev && P && prev.g === L.g && L.h < 0.75 * hm && t.trim().length < 16 && L.y0 - prev.y1 < 0.6 * hm;
      const same = prev && Math.abs(L.x0 - prev.x0) < 0.35 * L.h;   // starts where the line before did
      const brk = !small && (!prev || prev.g !== L.g || L.y0 - prev.y1 > 0.75 * Math.max(L.h, prev.h)
        || Math.abs(L.h - prev.h) > 0.25 * Math.max(L.h, prev.h)
        || BULLET.test(t)                                        // a list item
        || (L.x0 - x0 > 0.6 * L.h && !same && !(BULLET.test(prev.t) && L.x0 > prev.x0))   // indented: a new paragraph, a centred formula; not a list item's second line
        || x1 - prev.x1 > 3 * prev.h                            // the line before stopped short
        || L.y0 < prev.y0);
      if (!small) { prev = L; L.t = t; }
      if (brk) { P = { text: "", parts: [], lines: [] }; d._paras.push(P); }
      const k = d._paras.length - 1;
      let off = P.text.length;
      if (P.text) {
        if (/[A-Za-z]-$/.test(P.text) && /^[a-z]/.test(t)) { P.text = P.text.slice(0, -1); off--; P.parts[P.parts.length - 1].b--; }   // hyphenated at the line end
        else { P.text += " "; off++; }
      }
      P.text += t;
      L.items.forEach((i) => { i.s.dataset.pp = k; P.parts.push({ s: i.s, a: off + i.a, b: off + i.b, line: P.lines.length, r: [i.x0, i.y0, i.x1, i.y1] }); });
      P.lines.push([L.x0, L.y0, L.x1, L.y1]);
    });
  }
  // the paragraph under a point of a page (client coordinates), or -1
  function pdfParaAt(d, cx, cy) {
    const r = d.getBoundingClientRect(); if (!r.width || !d._paras) return -1;
    const x = (cx - r.left) / r.width, y = (cy - r.top) / r.height;
    let best = -1, bd = 0.012;   // within about a line of text
    d._paras.forEach((P, k) => P.lines.forEach(([x0, y0, x1, y1]) => {
      const dx = Math.max(x0 - x, 0, x - x1) * (r.width / r.height), dy = Math.max(y0 - y, 0, y - y1);
      const dd = Math.hypot(dx, dy);
      if (dd < bd) { bd = dd; best = k; }
    }));
    return best;
  }
  function currentPage() {
    if (!pdfState) return 1;
    const top = scroller.getBoundingClientRect().top;
    const i = pdfState.pages.findIndex((d) => d.getBoundingClientRect().bottom > top + 40);
    return i < 0 ? 1 : i + 1;
  }
  // Zoom keeps the point under the fingers (or the middle of the screen) where it is; pages are then redrawn sharp.
  const ZMAX = 4;
  function setZoom(z, fx, fy) {   // fx, fy: the focus, in px from the scroller's top left corner
    const st = pdfState, wrap = $(".pdf-pages", docEl); if (!st || !wrap) return;
    z = Math.max(1, Math.min(ZMAX, Math.round(z * 20) / 20));
    const old = st.zoom; if (z === old) return;
    const sr = scroller.getBoundingClientRect();
    const at = () => { const w = wrap.getBoundingClientRect(); return [w.left - sr.left + scroller.scrollLeft, w.top - sr.top + scroller.scrollTop]; };
    const [ox, oy] = at(), cx = scroller.scrollLeft + fx, cy = scroller.scrollTop + fy, k = z / old;
    st.zoom = z;
    docEl.style.setProperty("--pdf-zoom", z);
    docEl.classList.toggle("zoomed", z > 1);
    const [nx, ny] = at();
    scroller.scrollLeft = nx + (cx - ox) * k - fx;
    scroller.scrollTop = ny + (cy - oy) * k - fy;
    st.pages.forEach((d) => { d._z = 0; });
    requestAnimationFrame(() => st.pages.forEach((d) => { io.unobserve(d); io.observe(d); }));
  }
  $(".rd-zoom", R).addEventListener("click", () => {
    if (mode !== "pdf" || !pdfState) return;
    const z = pdfState.zoom < 1.6 ? 1.6 : pdfState.zoom < 2.2 ? 2.2 : 1;
    setZoom(z, scroller.clientWidth / 2, scroller.clientHeight / 2);
    toast(z === 1 ? "适合宽度" : `${z}×`);
  });
  // two fingers: the pages scale live (a CSS transform, no redraw), and on release take the new zoom for real
  let pinch = null;
  const dist = (t) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  scroller.addEventListener("touchstart", (e) => {
    if (mode !== "pdf" || !pdfState || e.touches.length !== 2) return;
    const wrap = $(".pdf-pages", docEl); if (!wrap) return;
    const sr = scroller.getBoundingClientRect(), wr = wrap.getBoundingClientRect();
    const fx = (e.touches[0].clientX + e.touches[1].clientX) / 2, fy = (e.touches[0].clientY + e.touches[1].clientY) / 2;
    pinch = { d0: dist(e.touches), wrap, k: 1, fx: fx - sr.left, fy: fy - sr.top, raf: 0 };
    wrap.style.transformOrigin = `${fx - wr.left}px ${fy - wr.top}px`;
    // its own GPU layer, painted once: the scale is then applied by the compositor instead of repainting every
    // canvas and the thousands of text-layer spans on each move
    wrap.style.willChange = "transform";
    docEl.classList.add("pinching");
  }, { passive: true });
  scroller.addEventListener("touchmove", (e) => {
    if (!pinch || e.touches.length !== 2) return;
    e.preventDefault();   // no scrolling while pinching
    const z0 = pdfState.zoom;
    pinch.k = Math.max(1 / z0, Math.min(ZMAX / z0, dist(e.touches) / pinch.d0));
    if (!pinch.raf) {   // touch events come faster than frames: one style change per frame
      const p = pinch;
      p.raf = requestAnimationFrame(() => { p.raf = 0; if (pinch === p) p.wrap.style.transform = `scale(${p.k})`; });
    }
  }, { passive: false });
  const endPinch = () => {
    if (!pinch) return;
    const p = pinch; pinch = null;
    if (p.raf) cancelAnimationFrame(p.raf);
    p.wrap.style.transform = ""; p.wrap.style.transformOrigin = ""; p.wrap.style.willChange = "";
    docEl.classList.remove("pinching");
    if (Math.abs(p.k - 1) > 0.03) setZoom(pdfState.zoom * p.k, p.fx, p.fy);
    else if (pdfState) pdfState.pages.forEach((d) => { io.unobserve(d); io.observe(d); });   // pages skipped mid-pinch
  };
  scroller.addEventListener("touchend", (e) => { if (e.touches.length < 2) endPinch(); });
  scroller.addEventListener("touchcancel", endPinch);
  docEl.addEventListener("click", (e) => {
    if (e.target.closest("[data-retry-pdf]")) open(cur, "pdf");
    if (e.target.closest("[data-ext]") && cur) openUrl(cur.pdf_url);
    if (e.target.closest("[data-open-page]") && cur) openUrl(cur.page_url || cur.arxiv_url);
  });

  // ---------------------------------------------------------------- header
  $(".rd-back", R).addEventListener("click", close);
  $(".rd-mode", R).addEventListener("click", () => { if (!cur) return; saveProgress(); open(cur, mode === "pdf" ? "html" : "pdf"); });
  const updateBar = () => {   // header buttons follow the mode and what this paper has
    const canPdf = !!(cur && cur.pdf_url && !/^(biorxiv|medrxiv)$/.test(cur.source || ""));
    $(".rd-mode", R).textContent = mode === "pdf" ? "网页版" : "PDF";
    $(".rd-mode", R).classList.toggle("hidden", mode === "external" || (mode === "pdf" && !!(cur && cur._noHtml)) || (mode === "html" && !canPdf));
    $(".rd-zoom", R).classList.toggle("hidden", mode !== "pdf");
    $(".rd-tocbtn", R).classList.toggle("hidden", mode !== "html" && mode !== "pdf");
  };
  new MutationObserver(updateBar).observe(docEl, { attributes: true, attributeFilter: ["class", "data-m"] });

  window.psReader = {
    open, close, isOpen, showPop, renderMath, paper: () => cur, pdfParaAt, hidePop, ensureToc,
    mode: () => mode, pageCount: () => (pdfState ? pdfState.pages.length : 0),
    back() {   // Android back: close the card, then the table of contents, then the reader
      if (!pop.classList.contains("hidden")) { hidePop(); return true; }
      if (!tocEl.classList.contains("hidden")) { tocEl.classList.add("hidden"); return true; }
      if (isOpen()) { close(); return true; }
      return false;
    },
  };
})();
