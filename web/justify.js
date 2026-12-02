// Paragraph-level justification for English text in narrow (phone) columns.
//
// The browser justifies line by line: it fills a line greedily and then pours all the leftover space into the
// 5–6 gaps of that line, which on a phone leaves big, uneven holes between words. This module chooses the line
// breaks for the whole paragraph at once (Knuth–Plass, as TeX does), using the soft hyphens app.js inserts, and
// lets each line absorb a little of its slack in letter spacing and shrink its spaces slightly when that gives a
// better paragraph. Each chosen line becomes a block <span class="jl">; the original HTML is kept in el._jsrc and
// put back by restore() (translation works on the original). If measuring does not match the real layout, the
// element is left with the browser's own justification.
(function () {
  "use strict";
  const SHY = "­";
  const O = {
    lsMax: 0.02, lsMin: 0.003,    // letter spacing a line may add / remove, in em
    lsCap: 1,                     // a loose line takes at most lsMax of letter spacing; the rest goes into the spaces
    stretch: 0.5, shrink: 0.15,   // how far a space may grow / shrink, as a fraction of its width
    hyphenPen: 50, mathPen: 150, flagDemerit: 3000, fitDemerit: 3000, tol: 2,
    // measured at 360 px (server/dev/justify_gaps.py): widest gap per line p95 2.1x a normal space (browser: 4.2x),
    // narrowest p5 0.93x; tighter shrink limits leave more loose lines, looser ones visibly cramp the text
  };
  const phone = window.matchMedia("(max-width: 600px)");
  const ctx = document.createElement("canvas").getContext("2d");
  const cache = new Map();
  const measure = (font, text) => {
    const k = font + "\n" + text;
    let w = cache.get(k);
    if (w == null) { ctx.font = font; w = ctx.measureText(text).width; if (cache.size > 20000) cache.clear(); cache.set(k, w); }
    return w;
  };
  const fontOf = (cs) => `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;

  // ---- items: boxes (unbreakable text), glue (a space), penalties (a possible break inside a word)
  const boxOf = (text, st) => ({ t: "b", text, w: measure(st.font, text) + st.ls * text.length, y: text.length * st.size * O.lsMax,
    z: text.length * st.size * O.lsMin, path: st.path, n: text.length, font: st.font, size: st.size, ls: st.ls });
  // inline elements' own margins, borders and padding (the 问题 / 摘要其余 labels) go to their first and last box
  function edges(items) {
    const first = new Map(), last = new Map();
    for (const it of items) if (it.t === "b") for (const p of it.path) { if (!first.has(p)) first.set(p, it); last.set(p, it); }
    for (const [p, it] of first) { const cs = getComputedStyle(p); it.w += (parseFloat(cs.marginLeft) || 0) + (parseFloat(cs.borderLeftWidth) || 0) + (parseFloat(cs.paddingLeft) || 0); }
    for (const [p, it] of last) { const cs = getComputedStyle(p); it.w += (parseFloat(cs.marginRight) || 0) + (parseFloat(cs.borderRightWidth) || 0) + (parseFloat(cs.paddingRight) || 0); }
  }
  // formulas (KaTeX / MathML) and images are measured as laid out and moved into the lines whole. KaTeX splits
  // inline math into pieces (.base) where TeX may break a line (after = or +): a long formula may break there too.
  const ATOM = ".m, .katex, math, img, .jx-atom";
  const BREAK = { brk: true };
  function* textAndAtoms(root) {
    for (const c of root.childNodes) {
      if (c.nodeType === 3) yield c;
      else if (c.nodeType === 1) {
        const bases = c.matches(".m, .katex") ? c.querySelectorAll(".katex-html > .base") : [];
        if (bases.length > 1) {
          const ml = c.querySelector(".katex-mathml");
          if (ml) yield ml;                       // invisible (screen readers, copy): no width
          for (let i = 0; i < bases.length; i++) { if (i) yield BREAK; yield bases[i]; }
        } else if (c.matches(ATOM)) yield c;
        else if (getComputedStyle(c).display !== "none") yield* textAndAtoms(c);
      }
    }
  }
  function tokenize(el) {
    const items = [], fonts = new Set(), styles = new Map();
    for (const node of textAndAtoms(el)) {
      if (node === BREAK) { items.push({ t: "p", w: 0, pen: O.mathPen, flag: 0, hy: 0 }); continue; }
      if (node.nodeType === 1) {
        const path = [];
        for (let p = node.parentNode; p !== el; p = p.parentNode) path.unshift(p);
        const w = node.classList.contains("katex-mathml") ? 0 : node.getBoundingClientRect().width;
        items.push({ t: "b", atom: node, text: "", w, y: 0, z: 0, n: 0, path, size: 0, ls: 0 });
        continue;
      }
      const parent = node.parentNode;
      let st = styles.get(parent);
      if (!st) {
        const cs = getComputedStyle(parent), path = [];
        for (let p = parent; p !== el; p = p.parentNode) path.unshift(p);
        st = { font: fontOf(cs), size: parseFloat(cs.fontSize), path, ls: parseFloat(cs.letterSpacing) || 0, nowrap: /^(nowrap|pre)$/.test(cs.whiteSpace) };
        styles.set(parent, st); fonts.add(st.font);
      }
      const { font, size, path, ls, nowrap } = st;
      const space = measure(font, " ");
      const re = /(\s+)|(\S+)/g;
      for (let m; (m = re.exec(node.data));) {
        if (m[1] && nowrap) { items.push(boxOf(" ", st)); continue; }   // e.g. "12 pp" in a .num: no break there
        if (m[1]) {
          const last = items[items.length - 1];
          if (last && last.t !== "g") items.push({ t: "g", w: space, y: space * O.stretch + size * O.lsMax, z: space * O.shrink + size * O.lsMin, path, n: 1 });
          continue;
        }
        const word = m[2];
        let seg = "";
        const box = () => { if (seg) items.push(boxOf(seg, st)); seg = ""; };
        for (let i = 0; i < word.length; i++) {
          const ch = word[i];
          if (ch === SHY) {
            if (seg && i < word.length - 1) { box(); items.push({ t: "p", w: measure(font, "-"), pen: O.hyphenPen, flag: 1, hy: 1 }); }
          } else if (ch === "-" && seg && i < word.length - 1 && word[i + 1] !== "-") {
            seg += ch; box(); items.push({ t: "p", w: 0, pen: O.hyphenPen, flag: 1, hy: 0 });
          } else if (ch === "/" && seg && i < word.length - 1) {   // URLs and "and/or": break after the slash
            seg += ch; box(); items.push({ t: "p", w: 0, pen: O.hyphenPen * 2, flag: 0, hy: 0 });
          } else seg += ch;
        }
        box();
      }
    }
    while (items.length && items[items.length - 1].t !== "b") items.pop();
    while (items.length && items[0].t !== "b") items.shift();
    edges(items);
    return { items, fonts };
  }

  // ---- Knuth–Plass: the breaks that minimise the paragraph's total demerits
  function breaks(items, lineWidth, tol) {
    const n = items.length, W = new Float64Array(n + 1), Y = new Float64Array(n + 1), Z = new Float64Array(n + 1);
    for (let i = 0; i < n; i++) {
      const it = items[i], g = it.t === "p" ? 0 : 1;
      W[i + 1] = W[i] + it.w * g; Y[i + 1] = Y[i] + (it.y || 0) * g; Z[i + 1] = Z[i] + (it.z || 0) * g;
    }
    const after = (b) => { let k = b + 1; while (k < n && items[k].t === "g") k++; return k; };
    let active = [{ pos: -1, start: 0, line: 0, fit: 1, dem: 0, flag: 0, prev: null }];
    for (let b = 0; b < n; b++) {
      const it = items[b];
      const legal = it.t === "p" ? it.pen < Infinity : it.t === "g" && items[b - 1] && items[b - 1].t === "b";
      if (!legal) continue;
      const forced = it.t === "p" && it.pen === -Infinity;
      const cands = [null, null, null, null];
      const keep = [];
      for (const a of active) {
        const lw = lineWidth(a.line);
        const L = W[b] - W[a.start] + (it.t === "p" ? it.w : 0);
        let r;
        if (L < lw) { const y = Y[b] - Y[a.start]; r = y > 0 ? (lw - L) / y : Infinity; }
        else if (L > lw) { const z = Z[b] - Z[a.start]; r = z > 0 ? (lw - L) / z : -Infinity; }
        else r = 0;
        if (!(r < -1) && !forced) keep.push(a);
        if (r < -1 || r > tol) continue;
        const bad = 100 * Math.abs(r) ** 3;
        let d = (1 + bad) ** 2;
        if (it.t === "p" && it.pen > 0) d += it.pen ** 2;
        else if (it.t === "p" && it.pen > -Infinity) d -= it.pen ** 2;
        if (it.flag && a.flag) d += O.flagDemerit;
        const fit = r < -0.5 ? 0 : r <= 0.5 ? 1 : r <= 1 ? 2 : 3;
        if (Math.abs(fit - a.fit) > 1) d += O.fitDemerit;
        d += a.dem;
        if (!cands[fit] || d < cands[fit].dem) cands[fit] = { pos: b, start: after(b), line: a.line + 1, fit, dem: d, flag: it.flag ? 1 : 0, prev: a, r };
      }
      active = keep.concat(cands.filter(Boolean));
      if (!active.length) return null;
    }
    let best = null;
    for (const a of active) if (a.pos === n - 1 && (!best || a.dem < best.dem)) best = a;
    if (!best) return null;
    const out = [];
    for (let a = best; a && a.pos >= 0; a = a.prev) out.unshift(a);
    return out;
  }

  // ---- rendering
  function lineEl(items, from, to, end, last, lw, margin) {
    const line = document.createElement("span");
    line.className = "jl" + (last ? " last" : "");
    let stack = [], cur = line, L = 0, chars = 0, gaps = 0, y = 0, z = 0, ly = 0, lz = 0, size = 0;
    for (let i = from; i < to; i++) {
      const it = items[i];
      if (it.t === "p") continue;
      const path = it.path;
      let k = 0;
      while (k < stack.length && k < path.length && stack[k].src === path[k]) k++;
      stack.length = k; cur = k ? stack[k - 1].el : line;
      for (; k < path.length; k++) { const e = path[k].cloneNode(false); cur.appendChild(e); stack.push({ src: path[k], el: e }); cur = e; }
      cur.appendChild(it.atom || document.createTextNode(it.t === "g" ? " " : it.text));
      L += it.w; chars += it.n; y += it.y; z += it.z;
      if (it.t === "g") gaps++;
      else if (!it.atom) { size = it.size; ly += it.n * it.size * O.lsMax; lz += it.n * it.size * O.lsMin; }
    }
    if (end && end.t === "p" && end.hy) {   // inside the last inline element, so a sentence highlight covers it
      const h = document.createElement("span");
      h.className = "jhy"; h.setAttribute("aria-hidden", "true"); h.textContent = "-";
      cur.appendChild(h); L += end.w;
    }
    if (!last && chars) {
      const slack = lw - margin - L;   // room for rounding; text-align-last: justify fills it
      if (slack >= 0 && y > 0) {
        const ls = Math.min((slack * (ly / y)) / chars, size * O.lsMax * O.lsCap);
        line.style.letterSpacing = ls.toFixed(3) + "px";
      } else if (slack < 0 && z > 0) {
        const share = lz / z, ls = (slack * share) / chars;
        line.style.letterSpacing = ls.toFixed(3) + "px";
        if (gaps) line.style.wordSpacing = ((slack * (1 - share)) / gaps).toFixed(3) + "px";
      }
    }
    return line;
  }

  // a floated drop cap replaces the CSS ::first-letter, so that its size is known when breaking the first lines
  function takeDropCap(items) {
    const first = items[0];
    if (!first || first.t !== "b" || first.atom) return null;
    const m = first.text.match(/^\p{P}*[\p{L}\p{N}]/u);
    if (!m) return null;
    first.text = first.text.slice(m[0].length);
    first.n = first.text.length;
    first.w = measure(first.font, first.text) + first.ls * first.text.length;
    first.y = first.n * first.size * O.lsMax; first.z = first.n * first.size * O.lsMin;
    return m[0];
  }

  // Justify el. Synchronous when its fonts are loaded (so a caller can measure right after), otherwise once
  // they are. Does nothing if el is already justified for its current width and font size, unless forced.
  function apply(el, force) {
    if (!el || !phone.matches || !/^en/i.test(el.closest("[lang]")?.getAttribute("lang") || "")) return;
    if (!el.clientWidth) return;   // hidden: a later call (or the ResizeObserver) does it
    const key = el.clientWidth + "|" + getComputedStyle(el).fontSize;
    if (!force && el._jsrc != null && el._jkey === key) return;
    if (!force && el._jsrc == null && el._jfail === key + "|" + el.innerHTML.length) return;   // failed here before: browser justification
    restore(el);
    el._jkey = key;
    const gen = (el._jgen = (el._jgen || 0) + 1);
    const { fonts } = tokenize(el);
    const missing = [...fonts].filter((f) => { try { return !document.fonts.check(f); } catch { return false; } });
    if (!missing.length) return layout(el, gen);
    return Promise.all(missing.map((f) => document.fonts.load(f).catch(() => null))).then(() => {
      if (el._jgen === gen && el.isConnected) layout(el, gen);
    });
  }

  function layout(el, gen) {
    const src = el.innerHTML;
    try {
      const { items } = tokenize(el);
      if (items.length < 8) return;
      const cs = getComputedStyle(el);
      const W = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
      const LH = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.5;
      const capText = el.matches(".sheet .abs") ? takeDropCap(items) : null;
      el._jsrc = src;
      el.classList.add("kp");
      el.textContent = "";
      let capIndent = 0, capBottom = 0;
      if (capText) {
        const cap = document.createElement("span");
        cap.className = "dropcap"; cap.textContent = capText;
        el.appendChild(cap);
        const r = cap.getBoundingClientRect(), er = el.getBoundingClientRect(), ccs = getComputedStyle(cap);
        capIndent = r.right + parseFloat(ccs.marginRight) - er.left - parseFloat(cs.paddingLeft);
        capBottom = r.bottom + parseFloat(ccs.marginBottom) - er.top - parseFloat(cs.paddingTop);
      }
      const lineWidth = (i) => (i * LH < capBottom ? W - capIndent : W);
      items.push({ t: "g", w: 0, y: 1e9, z: 0, path: [], n: 0 }, { t: "p", w: 0, pen: -Infinity, flag: 0 });
      const br = breaks(items, lineWidth, O.tol) || breaks(items, lineWidth, 10);
      if (!br) throw new Error("no breaks");
      // the real layout must agree with the measurements: no line may run past the right edge. A shrunk line
      // can come out a fraction of a pixel wider than measured; then lay out again with more room per line.
      const right = el.getBoundingClientRect().right - parseFloat(cs.paddingRight) + 1, rg = document.createRange();
      let fits = false;
      for (const margin of [0.5, 2]) {
        for (const old of [...el.childNodes]) if (old.nodeType === 3 || old.classList.contains("jl")) old.remove();
        let start = 0;
        br.forEach((a, i) => {
          el.appendChild(lineEl(items, start, a.pos, items[a.pos], i === br.length - 1, lineWidth(i), margin));
          if (items[a.pos].t === "g") el.appendChild(document.createTextNode(" "));   // not rendered between blocks; keeps copied text word-separated
          start = a.start;
        });
        fits = [...el.querySelectorAll(":scope > .jl")].every((line) => { rg.selectNodeContents(line); return rg.getBoundingClientRect().right <= right; });
        if (fits) break;
      }
      if (!fits) throw new Error("overflow");
      el._jerr = "";
      watch(el);
      relaid(el);
    } catch (e) {
      el._jerr = String(e && e.message || e);
      if (el._jgen === gen) { restore(el); el._jfail = el._jkey + "|" + el.innerHTML.length; }
    }
  }

  // the paragraph's nodes were replaced: whatever pointed into them (AI 解释 marks) has to be placed again
  const relaid = (el) => el.dispatchEvent(new Event("ps-relaid", { bubbles: true }));
  function restore(el) {
    if (!el || el._jsrc == null) return;
    el.innerHTML = el._jsrc; el._jsrc = null;
    el.classList.remove("kp");
    ro && ro.unobserve(el);
    relaid(el);
  }

  // width or font size changed (rotation, font setting): break the lines again
  const ro = window.ResizeObserver ? new ResizeObserver((entries) => {
    for (const { target: el } of entries) {
      if (el._jsrc == null || !el.isConnected) { ro.unobserve(el); continue; }
      if (el.clientWidth && el.clientWidth + "|" + getComputedStyle(el).fontSize !== el._jkey) requestAnimationFrame(() => apply(el, true));
    }
  }) : null;
  const watch = (el) => ro && ro.observe(el);
  document.fonts && document.fonts.addEventListener("loadingdone", () => {
    for (const el of document.querySelectorAll(".kp")) apply(el, true);
  });
  phone.addEventListener && phone.addEventListener("change", () => {
    for (const el of document.querySelectorAll(".kp")) restore(el);
  });

  window.psJustify = { apply, restore, opts: O };
})();
