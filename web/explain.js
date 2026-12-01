/* AI 解释 in the full-text reader (server/paperscroll/ai.py), only when the user turns it on and taps.
 *
 * A selection is never sent as it is: it is widened to the whole sentences it touches, within one paragraph, and
 * those sentences are highlighted so the reader sees exactly what will be explained before tapping. The words the
 * reader happened to select carry no meaning of their own (they may be a preposition). A display formula is
 * explained as a whole by tapping it. Anything more specific goes into 追问, in the reader's own words.
 */
(() => {
  "use strict";
  const A = window.psApp, R = window.psReader;
  if (!A || !R) return;
  const { $, $$, api, esc, toast } = A;

  // ---------------------------------------------------------------- is AI on, and which tool would run
  let st = null;
  async function refresh() {
    try { st = await api("/api/ai/state", { timeout: 30000 }); } catch { st = null; }
    if (!ready()) hideBtn();
    loadHistory();
    return st;
  }
  const ready = () => !!(st && st.enabled && st.usable);
  const tool = () => (st ? String(st.provider_name || "").replace(/ CLI$/, "") : "");

  // ---------------------------------------------------------------- a paragraph as characters and atoms
  // Every visible character keeps its DOM position, so sentences found in the text map back to a DOM range even
  // after justify.js has split the paragraph into lines and inserted hyphens. Formulas, citations and footnote marks
  // are single atoms: a period inside a formula never ends a sentence.
  const MATH = "\u0001", CITE = "\u0002", MARK = "\u0003";
  function model(p) {
    const ch = [], at = [];
    let lines = 0, broke = false;   // broke: the previous line ended inside a word (justify.js hyphen)
    const walk = (node) => {
      for (const c of node.childNodes) {
        if (c.nodeType === 3) {
          for (let i = 0; i < c.data.length; i++) {
            const x = c.data[i];
            if (x === "­") continue;
            ch.push(/\s/.test(x) ? " " : x); at.push({ n: c, o: i });
          }
        } else if (c.nodeType === 1) {
          if (c.classList.contains("jhy")) { broke = true; continue; }   // the hyphen justify.js shows at a line end
          // justify.js lines carry no space between them: put one back, except inside a word ("spa-|tial") or
          // after a real hyphen ("zeroth-|order")
          if (c.classList.contains("jl")) {
            const prev = ch[ch.length - 1];
            if (lines++ && !broke && prev !== " " && prev !== "-" && prev !== "‐") { ch.push(" "); at.push(null); }
            broke = false;
          }
          if (c.matches(".m")) { ch.push(MATH); at.push({ el: c }); continue; }
          if (c.matches("a.ref")) { ch.push(CITE); at.push({ el: c }); continue; }
          if (c.matches("a.fn, sup")) { ch.push(MARK); at.push({ el: c }); continue; }
          if (c.matches("sub, code")) { ch.push(MATH); at.push({ el: c }); continue; }
          walk(c);
        }
      }
    };
    walk(p);
    return { ch, at, text: ch.join("") };
  }

  // sentence ends: . ! ? (then closing quotes / brackets / footnote marks), a space, and a capital letter, a formula,
  // a citation or an opening quote / bracket. Not after the abbreviations papers use all the time.
  // case-sensitive on purpose: "30 ms. The" ends a sentence, "Ms. Smith" does not (measured on 2,245 arXiv paragraphs)
  const ABBR = /(?:^|[\s(\[])(?:[eE]\.g|[iI]\.e|et al|[cC]f|vs|resp|approx|w\.r\.t|a\.k\.a|Figs?|FIG|Eqs?|Eqn|Secs?|Sect|Tab|Refs?|Algo?|Thm|Def|Prop|Cor|Lem|Appx?|Ex|Nos?|no|Vol|pp|Ch|Dr|Mr|Ms|Prof|Jr|Inc|Ltd|Corp)$/;
  function sentences(t) {
    const out = [], re = /[.!?]["'”’)\]\u0003]*\s+/g;
    let start = 0, m;
    while ((m = re.exec(t))) {
      const end = m.index + m[0].length, next = t[end];
      if (next === undefined) break;
      if (!/[A-Z\u0001\u0002"“'(\[]/.test(next)) continue;
      if (t[m.index] === "." && ABBR.test(t.slice(Math.max(start, m.index - 12), m.index))) continue;
      out.push([start, end]); start = end;
    }
    out.push([start, t.length]);
    return out.filter(([a, b]) => t.slice(a, b).trim());
  }

  // ---------------------------------------------------------------- selection -> whole sentences
  const paras = () => $$(".rd-body p.tp", $("#reader"));
  const anchorOf = (p) => p.id || "p" + paras().indexOf(p);
  function inRange(r, x) {
    if (!x) return false;
    if (x.el) return r.intersectsNode(x.el);
    try { return r.comparePoint(x.n, x.o) === 0 && r.comparePoint(x.n, x.o + 1) === 0; } catch { return false; }
  }
  function domRange(M, a, b) {   // characters a..b (inclusive) as a DOM Range
    while (a <= b && (!M.at[a] || M.ch[a] === " ")) a++;
    while (b >= a && (!M.at[b] || M.ch[b] === " ")) b--;
    if (a > b) return null;
    const r = document.createRange(), s = M.at[a], e = M.at[b];
    if (s.el) r.setStartBefore(s.el); else r.setStart(s.n, s.o);
    if (e.el) r.setEndAfter(e.el); else r.setEnd(e.n, e.o + 1);
    return r;
  }
  function plain(M, a, b) {        // the text sent to the computer: formulas as $TeX$, citations as their label
    let s = "";
    for (let i = a; i < b; i++) {
      const x = M.at[i], c = M.ch[i];
      if (x && x.el) s += c === MATH && x.el.matches(".m") ? ` $${x.el.dataset.tex || x.el.textContent}$ ` : c === MARK && x.el.matches("a.fn") ? "" : x.el.textContent;
      else s += c;
    }
    return s.replace(/\s+/g, " ").trim();
  }
  function fromSelection(sel) {
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const r = sel.getRangeAt(0);
    const el = (n) => (n.nodeType === 1 ? n : n.parentElement);
    const p = el(r.startContainer)?.closest("#reader .rd-body p.tp");
    if (!p) return null;
    const M = model(p), S = sentences(M.text);
    let a = -1, b = -1;
    for (let i = 0; i < M.at.length; i++) if (M.ch[i] !== " " && inRange(r, M.at[i])) { if (a < 0) a = i; b = i; }
    if (a < 0) return null;
    const cut = !p.contains(r.endContainer);   // went on into the next paragraph: one paragraph at a time
    if (cut) b = M.at.length - 1;
    const s0 = S.findIndex(([, y]) => a < y), s1 = S.findIndex(([, y]) => b < y);
    if (s0 < 0 || s1 < 0) return null;
    const [x0] = S[s0], [, y1] = S[s1];
    return { kind: "sent", p, anchor: anchorOf(p), range: [s0, s1], n: s1 - s0 + 1, text: plain(M, x0, y1),
             dom: domRange(M, x0, y1 - 1), cut };
  }

  // a selection on a PDF page (papers read as PDF): the selected text as it is, with its page as the place
  function fromPdf(sel) {
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const n = sel.getRangeAt(0).startContainer, e = n.nodeType === 1 ? n : n.parentElement;
    const pg = e?.closest("#reader .pdf-page");
    if (!pg) return null;
    const text = sel.toString().replace(/-\s*\n\s*(?=[a-z])/g, "").replace(/\s+/g, " ").trim();
    if (text.length < 2) return null;
    return { kind: "sent", anchor: "pg" + pg.dataset.n, range: null, n: 1, text: text.slice(0, 6000), pdf: true };
  }

  // ---------------------------------------------------------------- highlight what will be explained
  const HL = "ps-explain";
  function mark(range) {
    if (!window.CSS || !CSS.highlights || !window.Highlight) return;
    if (range) CSS.highlights.set(HL, new Highlight(range)); else CSS.highlights.delete(HL);
  }

  // ---------------------------------------------------------------- the button (next to 译 选中内容, or under a formula)
  const btn = document.createElement("button");
  btn.className = "sel-tr ex-btn hidden";
  let unit = null;
  const attach = () => $("#app")?.append(btn);
  if (document.readyState !== "loading") attach(); else document.addEventListener("DOMContentLoaded", attach);
  const btnPara = document.createElement("button");   // 解释整段, under 解释这句
  btnPara.className = "sel-tr ex-btn ex-para hidden"; btnPara.textContent = "解释整段";
  const attach2 = () => $("#app")?.append(btnPara);
  if (document.readyState !== "loading") attach2(); else document.addEventListener("DOMContentLoaded", attach2);
  function hideBtn() { btn.classList.add("hidden"); btnPara.classList.add("hidden"); }
  function wholePara(p) {
    const M = model(p), S = sentences(M.text), n = M.ch.length;
    return { kind: "sent", p, anchor: anchorOf(p), range: [0, Math.max(0, S.length - 1)], n: S.length, text: plain(M, 0, n), dom: domRange(M, 0, n - 1) };
  }
  function placePara(u) {
    if (!u || u.kind !== "sent" || !u.p || u.n >= sentences(model(u.p).text).length) { btnPara.classList.add("hidden"); return; }
    btnPara.style.top = (btn.offsetTop + btn.offsetHeight + 8) + "px";
    btnPara.style.left = btn.style.left;
    btnPara.classList.remove("hidden");
  }
  function place(rect, below) {
    const app = $("#app").getBoundingClientRect(), tr = $(".sel-tr:not(.ex-btn)");
    let top = Math.min(rect.bottom - app.top + 10, app.height - 120), left = rect.left - app.left + rect.width / 2 - 70;
    if (!below && tr && !tr.classList.contains("hidden")) {   // beside 译; under it when there is no room
      const t = tr.getBoundingClientRect();
      top = t.top - app.top; left = t.right - app.left + 8;
      if (left + 170 > app.width) { left = t.left - app.left; top += t.height + 8; }
    }
    btn.style.top = Math.max(8, top) + "px";
    btn.style.left = Math.max(8, Math.min(left, app.width - 180)) + "px";
    btn.classList.remove("hidden");
  }
  // The reader's own selection is never changed: a long-press or drag selects exactly the words wanted (译 选中内容
  // translates just those); 解释 still covers the whole sentences, shown by the highlight. A tap selects one whole
  // sentence (tapSentence). Once the selection is gone, so are the highlight and the button.
  let selT = 0;
  function clearSent() { if (unit && unit.kind === "sent") { hideBtn(); mark(null); unit = null; } }
  document.addEventListener("selectionchange", () => {
    clearTimeout(selT);
    const s = document.getSelection();
    if (!s || s.isCollapsed) { clearSent(); return; }   // dismissed: nothing stays highlighted
    selT = setTimeout(() => {   // after app.js has placed 译 (350 ms)
      if (!ready() || !R.isOpen()) return;
      const sel = document.getSelection();
      const u = fromSelection(sel) || fromPdf(sel);
      if (!u) { clearSent(); return; }
      unit = u; mark(u.dom);
      btn.textContent = u.pdf ? `AI 解释 · ${tool()}` : `解释${u.n > 1 ? `这 ${u.n} 句` : "这句"} · ${tool()}`;
      place(sel.getRangeAt(0).getBoundingClientRect());
      placePara(u);
    }, 420);
  });

  // a tap on a paragraph selects the sentence under the finger (then 译 选中内容 / 解释这句 act on it)
  function caretAt(x, y) {
    if (document.caretPositionFromPoint) { const c = document.caretPositionFromPoint(x, y); return c && [c.offsetNode, c.offset]; }
    if (document.caretRangeFromPoint) { const r = document.caretRangeFromPoint(x, y); return r && [r.startContainer, r.startOffset]; }
    return null;
  }
  function tapSentence(p, x, y) {
    const c = caretAt(x, y); if (!c || !p.contains(c[0])) return false;
    const [node, off] = c, M = model(p), S = sentences(M.text);
    let k = -1;
    for (let i = 0; i < M.at.length; i++) {
      const a = M.at[i]; if (!a) continue;
      if (a.el ? a.el.contains(node) : a.n === node && a.o <= off) { k = i; if (a.el || a.o === off) break; }
    }
    if (k < 0) return false;
    const s = S.findIndex(([, b]) => k < b); if (s < 0) return false;
    const it = ready() && saved(anchorOf(p), s);
    if (it) { show({ ...it.unit, p, n: it.unit.range[1] - it.unit.range[0] + 1 }); return true; }   // explained before: show it again
    const r = domRange(M, S[s][0], S[s][1] - 1); if (!r) return false;
    const sel = document.getSelection(); sel.removeAllRanges(); sel.addRange(r);
    return true;
  }
  function formula(eq) {
    if (!ready()) return false;
    if (!eq.id) { toast("该公式无法解释"); return true; }
    const tag = eq.dataset.tag || "";
    const it = saved(eq.id);
    if (it) { show({ ...it.unit, el: eq }); return true; }
    unit = { kind: "eq", anchor: eq.id, tag, text: eq.dataset.tex || "", el: eq };
    const r = document.createRange(); r.selectNode(eq); mark(r);
    btn.textContent = `解释公式${tag ? " " + tag : ""} · ${tool()}`;
    place(eq.getBoundingClientRect(), true);
    return true;
  }
  btnPara.addEventListener("pointerdown", (e) => e.preventDefault());
  btnPara.addEventListener("click", () => {
    const u = unit; hideBtn();
    if (!u || !u.p) return;
    document.getSelection()?.removeAllRanges();
    $(".sel-tr:not(.ex-btn)")?.classList.add("hidden");
    show(wholePara(u.p));
  });
  btn.addEventListener("pointerdown", (e) => e.preventDefault());   // keep the selection while tapping
  btn.addEventListener("click", () => {
    const u = unit; hideBtn();
    if (!u) return;
    document.getSelection()?.removeAllRanges();
    $(".sel-tr:not(.ex-btn)")?.classList.add("hidden");
    show(u);
  });
  document.addEventListener("pointerdown", (e) => {
    if (e.target === btn || e.target === btnPara || btn.classList.contains("hidden")) return;
    if (unit && unit.kind === "eq" && !unit.el.contains(e.target)) { hideBtn(); mark(null); unit = null; }
  }, true);

  // ---------------------------------------------------------------- answers already made for this paper
  // Closing an answer loses nothing: explained sentences get a dotted underline (formulas a mark), and a tap on one
  // shows the saved answer at once (the computer keeps them).
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const DONE = "ps-explained";
  let hist = [], histFor = null, closedTips = 0, answered = false;
  const byAnchor = (k) => document.querySelector(`#reader [id="${CSS.escape(k)}"]`) || (/^p\d+$/.test(k) ? paras()[+k.slice(1)] : null);
  function saved(anchor, s) {
    for (let i = hist.length - 1; i >= 0; i--) {
      const u = hist[i].unit;
      if (u.anchor === anchor && (s == null || (u.range && u.range[0] <= s && s <= u.range[1]))) return hist[i];
    }
    return null;
  }
  function markDone() {
    $$("#reader .eq.ex-done").forEach((e) => e.classList.remove("ex-done"));
    const rs = [];
    if (ready()) for (const it of hist) {
      const u = it.unit, el = byAnchor(u.anchor);
      if (!el) continue;
      if (u.kind === "eq") { el.classList.add("ex-done"); continue; }
      if (!u.range || !el.matches("p.tp")) continue;
      const M = model(el), S = sentences(M.text), a = S[u.range[0]], b = S[u.range[1]];
      const r = a && b && domRange(M, a[0], b[1] - 1);
      if (r) rs.push(r);
    }
    if (!window.CSS || !CSS.highlights || !window.Highlight) return;
    if (rs.length) CSS.highlights.set(DONE, new Highlight(...rs)); else CSS.highlights.delete(DONE);
  }
  async function loadHistory() {
    const paper = R.isOpen() && R.paper();
    hist = []; histFor = paper ? paper.id : null;
    if (!paper || !ready()) { markDone(); return; }
    try {
      const r = await api("/api/ai/history/" + encodeURIComponent(paper.id), { timeout: 20000 });
      if (histFor !== paper.id) return;
      hist = r.items || [];
    } catch { return; }
    for (let i = 0; i < 60 && !$("#reader .rd-body p.tp"); i++) await sleep(250);   // the full text may still be loading
    if (histFor === paper.id) markDone();
  }
  let rsT = 0;
  window.addEventListener("resize", () => { clearTimeout(rsT); rsT = setTimeout(markDone, 900); });   // justify.js re-lays lines

  // ---------------------------------------------------------------- asking the computer, and showing the answer
  async function ask(u, extra, alive, tick) {
    const paper = R.paper(); if (!paper) throw new Error("没有打开的论文");
    const body = { id: paper.id, kind: u.kind, anchor: u.anchor, range: u.range || null, text: u.text, tag: u.tag || null, ...extra };
    const r = await api("/api/ai/explain", { method: "POST", body, timeout: 120000 });
    if (r.result) return r.result;
    const t0 = Date.now();
    for (;;) {
      await sleep(2000);
      if (!alive()) return null;
      const j = await api("/api/agents/job/" + r.job);
      if (j.state === "running") { tick(Math.round((Date.now() - t0) / 1000)); continue; }
      if (j.state === "done") return j.result;
      throw new Error(j.error || "失败");
    }
  }
  // model text: $...$ becomes a formula, the rest is escaped; line breaks kept
  function rich(s) {
    return String(s || "").split(/(\$[^$]+\$)/g).map((x) => /^\$[^$]+\$$/.test(x)
      ? `<span class="m" data-tex="${esc(x.slice(1, -1))}">${esc(x)}</span>` : esc(x).replace(/\n/g, "<br>")).join("");
  }
  // a place in the paper as the reader sees it: 公式 (3), §2.1.2, or 原文 — never an internal id like S2.SS1.p1
  function placeName(k) {
    if (/^pg\d+$/.test(k)) return `第 ${k.slice(2)} 页`;
    const t = document.querySelector(`#reader [id="${CSS.escape(k)}"]`);
    if (!t) return "原文";
    if (t.matches(".eq")) return t.dataset.tag ? "公式 " + t.dataset.tag : "公式";
    const h = t.closest("section")?.querySelector(":scope > .h");
    const num = h && (h.textContent.trim().match(/^([A-Z]?\d+(?:\.\d+)*)\s/) || [])[1];
    return num ? "§" + num : h ? h.textContent.replace(/译$/, "").trim().slice(0, 16) : "原文";
  }
  const goBtn = (k) => (k ? `<button class="rd-btn ex-go" data-go="${esc(k)}">${esc(placeName(k))}</button>` : "");
  const meta = (r) => `${esc(r.provider)}${r.model ? " · " + esc(r.model) : ""} · ${r.ts && Date.now() / 1000 - r.ts > 60 ? "已保存的结果" : r.seconds + " 秒"}`;

  // the saved explanation of this unit, whose follow-up questions and answers are shown again with it
  const sameUnit = (a, b) => a.anchor === b.anchor && a.kind === b.kind && JSON.stringify(a.range || null) === JSON.stringify(b.range || null) && a.text === b.text;
  const histOf = (u) => hist.find((h) => h.unit && sameUnit(h.unit, u));
  function qaItem(q) {
    const item = document.createElement("div");
    item.className = "ex-qi";
    item.innerHTML = `<div class="ex-q">${esc(q)}</div><div class="ex-a ex-wait">${esc(tool())} 正在回答…</div>`;
    return item;
  }
  function qaFill(a, r) {
    a.classList.toggle("ex-wait", false);
    a.innerHTML = `${rich(r.out.answer)} ${(r.out.where || []).map(goBtn).join("")}<div class="ex-meta">${meta(r)}</div>`;
    $$(".m", a).forEach((m) => R.renderMath(m));
  }

  function show(u) {
    const src = u.kind === "eq" ? `<div class="ex-src eq-src"><span class="m" data-tex="${esc(u.text)}"></span> ${esc(u.tag || "")}</div>`
      : `<div class="ex-src">${rich(u.text)}${u.cut ? '<div class="muted">（已截取至段落末尾）</div>' : ""}</div>`;
    R.showPop(`<div class="ex" data-k="${Date.now()}"><div class="pop-k">AI 解释</div>${src}
      <div class="ex-out"><div class="ex-wait">${esc(tool())} 正在看…</div></div>
      <div class="ex-qa"></div>
      <form class="ex-ask hidden"><input name="q" maxlength="500" placeholder="追问" autocomplete="off"><button class="rd-btn">问</button></form></div>`);
    const box = $(".rd-pop .ex"); if (!box) return;
    $$(".m", box).forEach((m) => R.renderMath(m));
    const alive = () => box.isConnected;
    const out = $(".ex-out", box), form = $(".ex-ask", box), qa = $(".ex-qa", box);
    for (const x of histOf(u)?.qa || []) {   // asked before: the conversation as it was
      const item = qaItem(x.q); qa.appendChild(item); qaFill($(".ex-a", item), { ...x, ts: x.ts || 1 });
    }
    const fill = (res) => {
      const o = res.out || {};
      out.innerHTML = `<div class="ex-plain">${rich(o.plain)}</div>
        ${o.role ? `<div class="ex-sec"><b>在文中的作用</b>${rich(o.role)}</div>` : ""}
        ${(o.terms || []).length ? `<div class="ex-sec"><b>术语与符号</b>${o.terms.map((t) => `<div class="ex-term"><span class="ex-t">${rich(t.term)}</span>${rich(t.meaning)} ${goBtn(t.where)}</div>`).join("")}</div>` : ""}
        <div class="ex-meta">${meta(res)} · <button class="ex-link" data-regen>重新生成</button></div>`;
      $$(".m", out).forEach((m) => R.renderMath(m));
      form.classList.remove("hidden");
      answered = true;
      if (res.unit && !histOf(res.unit)) { hist.push({ ...res, qa: [] }); markDone(); }
    };
    const fail = (e) => { out.innerHTML = `<div class="ex-err">解释失败：${esc(e.message || e)}</div><button class="rd-btn" data-retry>再试一次</button>`; };
    const run = (regen) => {
      out.innerHTML = `<div class="ex-wait">${esc(tool())} 正在看…</div>`;
      ask(u, { regen: !!regen }, alive, (s) => { const w = $(".ex-wait", out); if (w) w.textContent = `${tool()} 正在解释… ${s} 秒`; })
        .then((r) => { if (r && alive()) fill(r); }).catch((e) => { if (alive()) fail(e); });
    };
    out.addEventListener("click", (e) => {
      if (e.target.closest("[data-regen]")) run(true);
      if (e.target.closest("[data-retry]")) run(false);
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const q = form.q.value.trim(); if (!q) return;
      form.q.value = "";
      const item = qaItem(q);
      qa.appendChild(item);
      item.scrollIntoView({ block: "nearest" });
      const a = $(".ex-a", item);
      // waited for even after this window is closed: reopening the sentence then shows the answer
      ask(u, { question: q }, () => true, (s) => { if (alive()) a.textContent = `${tool()} 正在回答… ${s} 秒`; })
        .then((r) => {
          if (!r) return;
          const h = histOf(u);
          if (h && !(h.qa || []).some((x) => x.q === q)) (h.qa = h.qa || []).push({ q, out: r.out, provider: r.provider, model: r.model, seconds: r.seconds, ts: r.ts });
          if (alive()) qaFill(a, r);
        })
        .catch((e) => { if (alive()) { a.classList.remove("ex-wait"); a.innerHTML = `<span class="ex-err">${esc(e.message || e)}</span>`; } });
    });
    run(false);
  }

  function cleared() {
    mark(null); unit = null; hideBtn();
    if (answered && closedTips < 2) { closedTips++; toast("点带虚线的句子可再次查看"); }
    answered = false;
  }
  window.psExplain = { refresh, formula, tapSentence, cleared, on: ready, _sentences: sentences };
  refresh();
})();
