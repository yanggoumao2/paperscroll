"""Inline LaTeX in titles and abstracts ($15\\times$, $\\pi_0$, $d^{3/2}\\sqrt{n}$) as readable Unicode text.

arXiv titles and abstracts are plain text written by the authors, with TeX math between dollar signs. The cards
show text, not typeset formulas, so the math is turned into the closest plain-text form: symbols and Greek
letters as characters, simple super- and subscripts as ², ₁, fractions as a/b, accents as combining marks."""
from __future__ import annotations

import re

SYM = {
    # Greek
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
    "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π",
    "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ", "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "φ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ",
    "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    # operators and relations
    "times": "×", "cdot": "·", "pm": "±", "mp": "∓", "div": "÷", "ast": "∗", "star": "⋆", "circ": "∘", "bullet": "•",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠", "approx": "≈", "sim": "∼", "simeq": "≃",
    "cong": "≅", "equiv": "≡", "propto": "∝", "ll": "≪", "gg": "≫", "in": "∈", "notin": "∉", "ni": "∋",
    "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇", "cup": "∪", "cap": "∩", "setminus": "∖",
    "emptyset": "∅", "varnothing": "∅", "forall": "∀", "exists": "∃", "neg": "¬", "land": "∧", "lor": "∨",
    "wedge": "∧", "vee": "∨", "oplus": "⊕", "otimes": "⊗", "odot": "⊙", "nabla": "∇", "partial": "∂",
    "infty": "∞", "sum": "Σ", "prod": "Π", "int": "∫", "oint": "∮", "sqrt": "√",
    "to": "→", "rightarrow": "→", "longrightarrow": "⟶", "leftarrow": "←", "gets": "←", "leftrightarrow": "↔",
    "Rightarrow": "⇒", "Longrightarrow": "⟹", "Leftarrow": "⇐", "Leftrightarrow": "⇔", "iff": "⟺", "implies": "⟹",
    "mapsto": "↦", "uparrow": "↑", "downarrow": "↓", "Uparrow": "⇑", "Downarrow": "⇓", "nearrow": "↗", "searrow": "↘",
    "ell": "ℓ", "hbar": "ℏ", "Re": "ℜ", "Im": "ℑ", "aleph": "ℵ", "dagger": "†", "ddagger": "‡", "prime": "′",
    "degree": "°", "checkmark": "✓", "top": "⊤", "bot": "⊥", "perp": "⊥", "parallel": "∥", "angle": "∠",
    "ldots": "…", "cdots": "⋯", "dots": "…", "vdots": "⋮", "ddots": "⋱",
    "langle": "⟨", "rangle": "⟩", "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "mid": "|", "vert": "|",
    "Vert": "‖", "|": "‖", "lvert": "|", "rvert": "|", "lVert": "‖", "rVert": "‖",
    "{": "{", "}": "}", "%": "%", "&": "&", "#": "#", "_": "_", "$": "$",
    "log": "log", "ln": "ln", "exp": "exp", "min": "min", "max": "max", "arg": "arg", "argmin": "argmin",
    "argmax": "argmax", "sin": "sin", "cos": "cos", "tan": "tan", "lim": "lim", "sup": "sup", "inf": "inf",
    "det": "det", "dim": "dim", "Pr": "Pr", "deg": "deg", "ker": "ker", "tr": "tr",
    ",": " ", ";": " ", ":": " ", "!": "", " ": " ", "quad": " ", "qquad": " ", "enspace": " ", "thinspace": " ",
    "left": "", "right": "", "big": "", "Big": "", "bigg": "", "Bigg": "", "displaystyle": "", "textstyle": "",
    "limits": "", "nolimits": "", "middle": "",
}
WORDS = {"log", "ln", "exp", "min", "max", "arg", "argmin", "argmax", "sin", "cos", "tan", "lim", "sup", "inf", "det",
         "dim", "Pr", "deg", "ker", "tr"}
FONTS = {"mathrm", "mathbf", "mathit", "mathsf", "mathtt", "mathcal", "mathscr", "mathfrak", "text", "textbf", "textit",
         "textrm", "texttt", "textsf", "textsc", "emph", "operatorname", "boldsymbol", "bm", "mbox", "hbox", "textnormal",
         "mathnormal", "pmb", "underline", "smash", "mathring"}
BB = {"R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ", "E": "𝔼", "P": "ℙ", "1": "𝟙", "H": "ℍ", "F": "𝔽"}
ACCENT = {"tilde": "\u0303", "widetilde": "\u0303", "hat": "\u0302", "widehat": "\u0302", "bar": "\u0304",
          "overline": "\u0305", "vec": "\u20d7", "dot": "\u0307", "ddot": "\u0308", "check": "\u030c", "breve": "\u0306",
          "acute": "\u0301", "grave": "\u0300", "overrightarrow": "\u20d7"}
SUP = dict(zip("0123456789+-=()niabcdefghjklmoprstuvwxyzABDEGHIJKLMNOPRTUVW",
               "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵃᵇᶜᵈᵉᶠᵍʰʲᵏˡᵐᵒᵖʳˢᵗᵘᵛʷˣʸᶻᴬᴮᴰᴱᴳᴴᴵᴶᴷᴸᴹᴺᴼᴾᴿᵀᵁⱽᵂ"))
SUP.update({"⋆": "*", "∗": "*", "*": "*", "′": "′", "†": "†", "∘": "°", "°": "°", "T": "ᵀ", " ": ""})
SUB = dict(zip("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"))
SUB[" "] = ""

_TOKEN = re.compile(r"\\([A-Za-z]+|.)|([{}^_])|(\s+)|(.)", re.S)


def _tokens(s: str) -> list[tuple[str, str]]:
    out = []
    for m in _TOKEN.finditer(s):
        if m.group(1) is not None:
            out.append(("cmd", m.group(1)))
        elif m.group(2):
            out.append((m.group(2), m.group(2)))
        elif m.group(3):
            out.append(("sp", " "))
        else:
            out.append(("ch", m.group(4)))
    return out


class _P:
    def __init__(self, s: str):
        self.t = _tokens(s)
        self.i = 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def arg(self) -> str:
        """One argument: a {group} or a single token."""
        while self.peek()[0] == "sp":
            self.i += 1
        kind, v = self.peek()
        if kind == "{":
            self.i += 1
            return self.seq(stop="}")
        if kind is None:
            return ""
        return self.atom()

    def optarg(self) -> str:
        if self.peek() == ("ch", "["):
            self.i += 1
            out = []
            while self.peek()[0] is not None and self.peek() != ("ch", "]"):
                out.append(self.atom())
            self.i += 1
            return "".join(out)
        return ""

    def atom(self) -> str:
        kind, v = self.take()
        if kind == "cmd":
            if v in FONTS:
                return self.arg()
            if v in ("mathbb", "mathds", "mathbbm"):
                a = self.arg()
                return "".join(BB.get(c, c) for c in a)
            if v in ACCENT:
                a = self.arg()
                return a + ACCENT[v] if len(a) == 1 else a
            if v in ("frac", "dfrac", "tfrac"):
                a, b = self.arg(), self.arg()
                return f"{_wrap(a)}/{_wrap(b)}"
            if v == "sqrt":
                n = self.optarg()
                a = self.arg()
                root = {"3": "∛", "4": "∜"}.get(n, "√")
                return root + _wrap(a)
            if v in ("mathop", "textup", "url", "ce", "pu", "num", "mathrlap", "mathllap"):
                return self.arg()
            if v in ("hspace", "vspace", "label", "cite", "citep", "citet", "citealp", "ref", "eqref", "autoref", "cref",
                     "Cref", "footnote", "footnotemark", "thanks", "includegraphics"):
                self.optarg()
                self.arg()
                return ""
            if v == "href":
                self.arg()
                return self.arg()
            if v in ("SI", "qty"):
                a = self.arg()
                return a + " " + self.arg()
            if v in ("em", "it", "bf", "rm", "sc", "tt", "sf", "normalfont", "small", "large", "Large", "footnotesize",
                     "scriptsize", "tiny", "huge", "Huge", "noindent", "newline", "linebreak", "centering", "xspace"):
                return ""
            if v in ("percent",):
                return "%"
            if v in SYM:
                return SYM[v]
            return v   # unknown command: its name is the best guess (\TeX, \LaTeX, author macros)
        if kind == "{":
            return self.seq(stop="}")
        if kind == "}":
            return ""
        if kind in ("^", "_"):
            a = self.arg()
            return _script(a, kind == "^")
        if kind == "sp":
            return " "
        if kind == "ch" and v == "~":
            return " "
        if kind == "ch" and v == "'":
            return "′"
        return v or ""

    def seq(self, stop: str | None = None) -> str:
        out = []
        while True:
            kind, v = self.peek()
            if kind is None:
                break
            if stop and kind == stop:
                self.i += 1
                break
            piece = self.atom()
            # operator names written as commands keep a space from a preceding letter or digit: n\log n -> n log n
            if kind == "cmd" and v in WORDS and out and out[-1][-1:] not in " ({[|":
                piece = " " + piece
            out.append(piece)
        return "".join(out)


def _wrap(s: str) -> str:
    s = s.strip()
    return s if len(s) <= 1 or re.fullmatch(r"[\w.]+|\(.*\)", s) else f"({s})"


def _script(a: str, sup: bool) -> str:
    a = a.strip()
    table = SUP if sup else SUB
    if a and all(c in table for c in a):
        return "".join(table[c] for c in a)
    if sup and a in ("∘", "°"):
        return "°"
    if not a:
        return ""
    return ("^" if sup else "_") + (a if len(a) == 1 else f"({a})")


def math_to_text(tex: str) -> str:
    try:
        out = _P(tex).seq()
    except Exception:
        out = re.sub(r"[{}\\]", "", tex)
    return re.sub(r"\s{2,}", " ", out).strip()


_MATH = re.compile(r"(?<!\\)\$\$(.+?)(?<!\\)\$\$|(?<!\\)\$((?:[^$\\]|\\.){1,400}?)(?<!\\)\$|\\\((.+?)\\\)", re.S)


def clean_math(text: str) -> str:
    """Replace every $...$ / $$...$$ / \\(...\\) in plain text by its Unicode reading."""
    if not text or ("$" not in text and "\\(" not in text):
        return text or ""
    out = _MATH.sub(lambda m: math_to_text(m.group(1) or m.group(2) or m.group(3) or ""), text)
    return out.replace("\\$", "$")


_LOOSE = re.compile(r"\\[A-Za-z]+\*?(?:\s*(?:\{(?:[^{}]|\{[^{}]*\})*\}|\[[^\]]{0,40}\]))*")


def clean_tex(text: str) -> str:
    """Math in dollars, then any command left in the prose (\\cite{..}, \\href{..}{..}, \\le, author macros)."""
    out = clean_math(text)
    if "\\" in out:
        out = _LOOSE.sub(lambda m: math_to_text(m.group(0)), out)
        out = re.sub(r" {2,}", " ", out).replace(" ,", ",").replace(" .", ".")
    return out
