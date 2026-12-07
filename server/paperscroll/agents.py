"""Coding-agent CLIs and local model servers already installed on this computer (Codex, Claude Code, Gemini CLI,
Antigravity, Cursor, OpenCode, Ollama, ...), plus DeepSeek through an API key the user enters: detection, and a
single headless call used by the AI features.

PaperScroll never stores or asks for the CLIs' credentials: it runs the user's own signed-in CLI as a child
process, so the cost lands on the subscription the user already has. The one exception is the DeepSeek API key,
which the user types into settings (stored in config.json like the DeepL key) and which is sent only to DeepSeek. Each call runs in an empty scratch folder,
read-only where the CLI supports it, with the prompt passed on stdin (or in a file) and never as a shell string,
because paper text is untrusted input."""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import httpx

log = logging.getLogger("paperscroll.agents")

WIN = sys.platform == "win32"
HOME = Path.home()
NO_WINDOW = 0x08000000 if WIN else 0          # CREATE_NO_WINDOW: no console flashing up from the desktop app
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/\-]{1,80}$")   # model names are passed as arguments: nothing shell-like


class AgentError(Exception):
    pass


@dataclass
class Spec:
    id: str
    name: str
    vendor: str
    kind: str                       # "cli" (agent CLI) | "http" (local model server) | "api" (hosted, API key)
    bins: list[str] = field(default_factory=list)
    version_args: list[str] = field(default_factory=lambda: ["--version"])
    auth_args: list[str] | None = None          # exit code 0 = signed in
    cred_files: list[str] = field(default_factory=list)   # presence only; never read
    cred_env: list[str] = field(default_factory=list)
    headless: str = "none"          # "verified" | "experimental" | "none"
    note: str = ""
    url: str = ""                   # http / api kind: base URL
    key: str = ""                   # api kind: the config entry holding the API key


SPECS: list[Spec] = [
    Spec("codex", "Codex CLI", "OpenAI", "cli", ["codex"], auth_args=["login", "status"],
         cred_files=["~/.codex/auth.json"], cred_env=["OPENAI_API_KEY"], headless="verified"),
    Spec("claude", "Claude Code", "Anthropic", "cli", ["claude"], auth_args=["auth", "status"],
         cred_files=["~/.claude/.credentials.json"], cred_env=["ANTHROPIC_API_KEY"], headless="verified"),
    Spec("gemini", "Gemini CLI", "Google", "cli", ["gemini"], cred_files=["~/.gemini/oauth_creds.json"],
         cred_env=["GEMINI_API_KEY", "GOOGLE_API_KEY"], headless="experimental"),
    # the Antigravity CLI (agy), not the IDE: on PATH after `agy install`, or the copy T3 Code downloads for itself
    Spec("antigravity", "Antigravity", "Google", "cli", ["agy"], headless="verified"),
    Spec("cursor", "Cursor Agent", "Cursor", "cli", ["cursor-agent", "agent"], cred_env=["CURSOR_API_KEY"],
         headless="experimental"),
    Spec("opencode", "OpenCode", "SST", "cli", ["opencode"], headless="experimental"),
    Spec("qwen", "Qwen Code", "Alibaba", "cli", ["qwen"], cred_env=["DASHSCOPE_API_KEY"], headless="experimental"),
    # TRAE CLI 2.0 (ByteDance; Doubao, DeepSeek and other models behind one TRAE sign-in). `exec` mirrors `codex exec`.
    # Per docs.trae.cn it is only for TRAE Enterprise flagship-plan customers (checked 2026-12-06).
    Spec("trae", "TRAE CLI", "字节跳动", "cli", ["traecli"], auth_args=["login", "status"], headless="experimental",
         note="可用豆包、DeepSeek 等模型；仅 TRAE 企业版旗舰版账号能用"),
    Spec("copilot", "GitHub Copilot CLI", "GitHub", "cli", ["copilot"], headless="none",
         note="已检测；无界面调用的权限参数还没核实，暂不调用"),
    Spec("grok", "Grok CLI", "xAI", "cli", ["grok"], headless="none"),
    Spec("kiro", "Kiro CLI", "AWS", "cli", ["kiro-cli", "kiro"], headless="none"),
    Spec("kimi", "Kimi CLI", "Moonshot", "cli", ["kimi"], headless="none"),
    Spec("pi", "Pi", "pi.dev", "cli", ["pi"], headless="none"),
    Spec("amp", "Amp", "Sourcegraph", "cli", ["amp"], headless="none"),
    # OpenAI-compatible chat API (api-docs.deepseek.com); pay-as-you-go from the user's own DeepSeek balance
    Spec("deepseek", "DeepSeek", "DeepSeek（API key）", "api", url="https://api.deepseek.com", key="deepseek_api_key",
         headless="experimental"),
    Spec("ollama", "Ollama", "本地模型", "http", ["ollama"], url="http://127.0.0.1:11434", headless="verified"),
    Spec("lmstudio", "LM Studio", "本地模型", "http", ["lms"], url="http://127.0.0.1:1234", headless="experimental"),
]
BY_ID = {s.id: s for s in SPECS}


# ------------------------------------------------------------------ detection

def _extra_dirs() -> list[Path]:
    """Install folders a GUI-started app often lacks on PATH (macOS apps get a bare PATH; Windows tasks may too)."""
    e = os.environ
    d = [HOME / ".local/bin", HOME / ".bun/bin", HOME / ".cargo/bin", HOME / ".npm-global/bin", HOME / ".opencode/bin",
         HOME / ".volta/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    if WIN:
        appdata, local = Path(e.get("APPDATA", "")), Path(e.get("LOCALAPPDATA", ""))
        d += [appdata / "npm", local / "Programs/Ollama", local / "Programs/cursor/resources/app/bin",
              HOME / ".gemini/antigravity/bin", local / "Programs/antigravity/bin", HOME / "scoop/shims",
              HOME / ".lmstudio/bin", local / "Programs/TraeCLI/bin"]
    else:
        # the Codex desktop app's own copy of the CLI on macOS (assumed to match the Windows layout; not checked)
        d += [HOME / ".lmstudio/bin", HOME / ".antigravity/antigravity/bin",
              Path("/Applications/Antigravity.app/Contents/Resources/app/bin"),
              Path("/Applications/Codex.app/Contents/Resources")]
    nvm = HOME / ".nvm/versions/node"
    if nvm.is_dir():
        d += sorted((p / "bin" for p in nvm.iterdir()), reverse=True)
    return [p for p in d if p.is_dir()]


def _t3_agy() -> str | None:
    """T3 Code keeps its own Antigravity CLI in ~/.t3/tools/antigravity-acp/<platform>-<arch>/versions/<release>/,
    with the current release named in active.json next to it."""
    root = HOME / ".t3" / "tools" / "antigravity-acp"
    try:
        for plat in root.iterdir():
            rel = json.loads((plat / "active.json").read_text(encoding="utf-8")).get("releaseId", "")
            for name in ("agy.exe", "agy", "antigravity"):
                exe = plat / "versions" / rel / name
                if rel and exe.is_file():
                    return str(exe)
    except (OSError, ValueError):
        pass
    return None


def _codex_desktop() -> str | None:
    """The Codex desktop app (Microsoft Store package) carries the CLI in app\\resources\\codex.exe, which is not on
    PATH and has no command alias. Listing C:\\Program Files\\WindowsApps is denied to users, so the folder comes from
    the per-user package registry. Measured 2026-12-06: that codex.exe runs from outside the package and shares
    ~/.codex (sign-in included) with the npm CLI."""
    if not WIN:
        return None
    import winreg
    key = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                name = winreg.EnumKey(k, i)
                if not name.startswith("OpenAI.Codex_"):
                    continue
                with contextlib.suppress(OSError), winreg.OpenKey(k, name) as pk:
                    exe = Path(winreg.QueryValueEx(pk, "PackageRootFolder")[0]) / "app" / "resources" / "codex.exe"
                    if exe.is_file():
                        ver = tuple(int(x) for x in re.findall(r"\d+", name.split("_")[1])[:4])
                        found.append((ver, str(exe)))
    except OSError:
        return None
    return max(found)[1] if found else None   # an old version can linger next to the new one during an update


def _which(names: list[str]) -> str | None:
    path = os.pathsep.join([os.environ.get("PATH", "")] + [str(p) for p in _extra_dirs()])
    for n in names:
        p = shutil.which(n, path=path)
        if p:
            return p
    if "codex" in names:
        return _codex_desktop()
    return _t3_agy() if "agy" in names else None


def _argv(exe: str, args: list[str]) -> list[str]:
    # .cmd/.bat shims (npm on Windows) are started by cmd.exe; arguments here are fixed or regex-checked, never prompt text
    if WIN and exe.lower().endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c", exe, *args]
    return [exe, *args]


def _quick(exe: str, args: list[str], timeout: float = 10) -> tuple[int, str]:
    try:
        r = subprocess.run(_argv(exe, args), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        return r.returncode, ANSI.sub("", (r.stdout or "") + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return -1, "timeout"
    except OSError as e:
        return -2, str(e)


def _first_version(text: str) -> str | None:
    m = re.search(r"\d+\.\d+(?:\.\d+)?(?:[-+.][0-9A-Za-z.]+)?", text)
    return m.group(0) if m else None


def _detect_cli(s: Spec) -> dict:
    exe = _which(s.bins)
    out = {"id": s.id, "name": s.name, "vendor": s.vendor, "kind": s.kind, "installed": bool(exe), "path": exe,
           "version": None, "signed_in": None, "headless": s.headless, "note": s.note, "models": []}
    if not exe:
        out["note"] = ""
        return out
    if s.id == "codex" and "WindowsApps" in exe:
        out["note"] = "用的是 Codex 桌面版自带的命令行"
    if s.version_args:
        code, text = _quick(exe, s.version_args)
        if code == 0:
            out["version"] = _first_version(text)
        else:   # e.g. VS Code's copilot shim that only offers to install the real CLI
            out["installed"] = code != -2
            out["note"] = out["note"] or f"能找到但 {' '.join(s.version_args)} 失败：{text[:80]}"
    if s.auth_args:
        code, _ = _quick(exe, s.auth_args, timeout=15)
        out["signed_in"] = code == 0
    elif s.cred_files or s.cred_env:
        out["signed_in"] = any(Path(os.path.expanduser(f)).exists() for f in s.cred_files) or \
            any(os.environ.get(k) for k in s.cred_env) or None
    return out


def _detect_http(s: Spec) -> dict:
    exe = _which(s.bins)
    out = {"id": s.id, "name": s.name, "vendor": s.vendor, "kind": s.kind, "installed": bool(exe), "path": exe,
           "version": None, "signed_in": None, "headless": s.headless, "note": s.note, "models": [],
           "running": False}
    try:
        if s.id == "ollama":
            r = httpx.get(s.url + "/api/tags", timeout=2)
            r.raise_for_status()
            ms = sorted(r.json().get("models", []), key=lambda m: m.get("size") or 0)   # smallest = cheapest first
            out["models"] = [m["name"] for m in ms]
            try:
                out["version"] = httpx.get(s.url + "/api/version", timeout=2).json().get("version")
            except Exception:
                pass
        else:
            r = httpx.get(s.url + "/v1/models", timeout=2)
            r.raise_for_status()
            out["models"] = [m["id"] for m in r.json().get("data", [])]
        out["installed"] = out["running"] = True
    except Exception:
        if exe:
            out["note"] = "已安装但服务没在运行"
    if out["running"] and not out["models"]:
        out["note"] = "服务在运行，但还没有下载模型"
    return out


def _api_key(s: Spec) -> str:
    from . import config
    return (config.load().get(s.key) or "").strip()


def _detect_api(s: Spec) -> dict:
    """A saved key = "installed"; listing the models checks the key (no tokens spent), and DeepSeek's balance is
    shown in settings, since every call is paid from it."""
    out = {"id": s.id, "name": s.name, "vendor": s.vendor, "kind": s.kind, "installed": False, "path": None,
           "version": None, "signed_in": None, "headless": s.headless, "note": "", "models": []}
    k = _api_key(s)
    if not k:
        return out
    out["installed"] = True
    h = {"Authorization": f"Bearer {k}"}
    try:
        r = httpx.get(s.url + "/models", headers=h, timeout=8)
        if r.status_code == 401:
            out.update(signed_in=False, note="API key 无效，请重新填写")
            return out
        r.raise_for_status()
        out["models"] = [m["id"] for m in r.json().get("data", []) if MODEL_RE.match(m.get("id", ""))]
        out["signed_in"] = True
    except Exception as e:   # offline: keep it usable, the call itself will report what is wrong
        out["note"] = f"暂时连不上 DeepSeek（{type(e).__name__}）"
    if out["signed_in"]:
        try:
            b = httpx.get(s.url + "/user/balance", headers=h, timeout=8).json()
            bal = "，".join(f"{i.get('total_balance')} {i.get('currency')}" for i in b.get("balance_infos", []))
            out["note"] = f"账户余额：{bal or '0'}" + ("" if b.get("is_available", True) else "（余额不足，调用会失败）")
        except Exception:
            pass
    return out


_cache: dict = {"at": 0.0, "list": None}
_cache_lock = threading.Lock()


def detect(force: bool = False) -> list[dict]:
    """Everything above, probed in parallel (each CLI's --version can take a second or two). Cached for 5 minutes."""
    with _cache_lock:
        if not force and _cache["list"] is not None and time.time() - _cache["at"] < 300:
            return _cache["list"]
        detectors = {"http": _detect_http, "api": _detect_api}
        with ThreadPoolExecutor(max_workers=8) as ex:
            res = list(ex.map(lambda s: detectors.get(s.kind, _detect_cli)(s), SPECS))
        for r in res:
            r["usable"] = bool(r["installed"] and r["headless"] != "none" and r["signed_in"] is not False
                               and (r["kind"] != "http" or r["models"]))
        _cache.update(at=time.time(), list=res)
        return res


def get(pid: str) -> dict | None:
    return next((p for p in detect() if p["id"] == pid), None)


def _why_not(p: dict) -> str:
    if not p["installed"]:
        return "还没有填 API key（设置 → AI 工具）" if p["kind"] == "api" else "没有安装"
    if p["headless"] == "none":
        return p["note"] or "还不支持后台调用"
    if p["signed_in"] is False:
        return p["note"] if p["kind"] == "api" else "还没登录（在终端里运行它登录一次）"
    if p["kind"] == "http" and not p["models"]:
        return p["note"] or "没有模型"

    return "不可用"


def pick(preferred: str | None = None, strict: bool = False) -> dict:
    """The provider to use. strict: exactly the requested one or an error (a test of Claude must never quietly
    run Codex); otherwise the requested one if usable, else the default from settings, else the first usable."""
    ps = detect()
    if preferred:
        p = next((x for x in ps if x["id"] == preferred), None)
        if p and p["usable"]:
            return p
        if strict:
            raise AgentError(f"{p['name'] if p else preferred}：{_why_not(p) if p else '未知工具'}")
    from . import config
    dflt = config.load().get("agent_provider")
    p = next((x for x in ps if x["usable"] and x["id"] == dflt), None) or next((x for x in ps if x["usable"]), None)
    if not p:
        raise AgentError("这台电脑上没有可用的 AI 工具（Codex、Claude Code、Gemini CLI 等命令行工具，或 Ollama 本机模型）")
    return p


# ------------------------------------------------------------------ models (the cheapest by default)

CHEAP_WORDS = ("affordable", "cheap", "mini", "nano", "lite", "luna", "haiku", "flash")
CLAUDE_MODELS = [("haiku", "Haiku（最便宜、最快）"), ("sonnet", "Sonnet"), ("opus", "Opus（最强、最贵）")]


def _codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or HOME / ".codex")


def _codex_models() -> list[dict]:
    """The models Codex itself lists (its own cache of the server's catalogue): no network, no quota."""
    try:
        d = json.loads((_codex_home() / "models_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for m in sorted(d.get("models", []), key=lambda m: m.get("priority", 99)):
        if m.get("visibility") != "list" or not MODEL_RE.match(m.get("slug", "")):
            continue
        desc = m.get("description") or ""
        retiring = (m.get("upgrade") or {}).get("retirement_at")
        cheap = any(w in (desc + " " + m["slug"]).lower() for w in CHEAP_WORDS)
        out.append({"id": m["slug"], "name": m.get("display_name") or m["slug"], "note": desc[:80],
                    "cheap": cheap, "retiring": bool(retiring)})
    return out


def models_for(pid: str) -> list[dict]:
    """[{id, name, note, cheapest}] for the settings menu; the first entry flagged cheapest is the default.
    An empty list means the tool's own default model is used."""
    if pid == "codex":
        ms = _codex_models()
        # cheapest: a model described as affordable / small, not about to be retired, newest (lowest priority) first
        best = next((m for m in ms if m["cheap"] and not m["retiring"]), None) or next((m for m in ms if m["cheap"]), None)
        return [{"id": m["id"], "name": m["name"], "note": m["note"], "cheapest": m is best} for m in ms]
    if pid == "claude":
        return [{"id": k, "name": n, "note": "", "cheapest": k == "haiku"} for k, n in CLAUDE_MODELS]
    if pid == "antigravity":
        ms = _agy_models()
        best = next((m for m in ms if "flash" in m[0] and m[0].endswith("-low")), None) or \
            next((m for m in ms if "flash" in m[0]), None)
        return [{"id": k, "name": n, "note": "", "cheapest": (k, n) == best} for k, n in ms]
    p = next((x for x in (_cache["list"] or []) if x["id"] == pid), None)
    if pid == "deepseek":
        # deepseek-chat answers directly; deepseek-reasoner thinks first (slower, more tokens, so it costs more)
        ms = (p or {}).get("models") or ["deepseek-chat", "deepseek-reasoner"]
        best = next((m for m in ms if "chat" in m or "flash" in m), ms[0])
        return [{"id": m, "name": m + ("（推理，更慢更贵）" if "reason" in m else ""), "note": "", "cheapest": m == best}
                for m in ms]
    if p and p["kind"] == "http":   # local models, sorted smallest first
        return [{"id": m, "name": m, "note": "", "cheapest": i == 0} for i, m in enumerate(p["models"])]
    return []


_agy_cache: dict = {"at": 0.0, "list": []}


def _agy_models() -> list[tuple[str, str]]:
    """`agy models` (asks Google for the list, spends no quota): 'id<TAB>name' lines. Cached for 10 minutes."""
    if time.time() - _agy_cache["at"] < 600:
        return _agy_cache["list"]
    exe = _which(["agy"])
    out = []
    if exe:
        code, text = _quick(exe, ["models"], timeout=30)
        for line in text.splitlines():
            k, _, n = line.partition("\t")
            if n and MODEL_RE.match(k.strip()):
                out.append((k.strip(), n.strip()))
    _agy_cache.update(at=time.time(), list=out)
    return out


def model_for(pid: str) -> str | None:
    """The model set in settings for this tool if it is still offered, else the cheapest, else the tool's default."""
    from . import config
    ms = models_for(pid)
    want = (config.load().get("agent_models") or {}).get(pid)
    if want and (not ms or any(m["id"] == want for m in ms)):
        return want
    return next((m["id"] for m in ms if m["cheapest"]), None)


# ------------------------------------------------------------------ quota left

def _codex_usage() -> dict | None:
    """Codex writes its rate-limit windows into every session log; the newest log has the latest numbers. (Our own
    calls are --ephemeral so they stay out of the user's Codex history, which also means they write none.)"""
    root = _codex_home() / "sessions"
    try:
        files = []
        for y in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True)[:2]:
            for m in sorted((p for p in y.iterdir() if p.is_dir()), reverse=True)[:2]:
                for d in sorted((p for p in m.iterdir() if p.is_dir()), reverse=True)[:3]:
                    files += d.glob("*.jsonl")
        files = sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[:5]
    except OSError:
        return None
    for f in files:
        try:
            with f.open("rb") as fh:
                fh.seek(max(0, f.stat().st_size - 400_000))
                lines = fh.read().decode("utf-8", "replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            rl = (ev.get("payload") or {}).get("rate_limits") or {}
            wins = []
            for k in ("primary", "secondary"):
                w = rl.get(k)
                if w and w.get("used_percent") is not None:
                    wins.append({"minutes": w.get("window_minutes"), "used": round(float(w["used_percent"]), 1),
                                 "resets_at": w.get("resets_at")})
            if wins:
                return {"windows": wins, "plan": rl.get("plan_type"), "at": ev.get("timestamp"),
                        "source": "Codex 最近一次会话的记录"}
    return None


def _save_claude_usage(info: dict) -> None:
    from . import db
    wins = []
    for k, minutes in (("five_hour", 300), ("seven_day", 10080)):
        w = (info.get("unifiedWindows") or {}).get(k)
        if w and w.get("utilization") is not None:
            wins.append({"minutes": minutes, "used": round(100 * float(w["utilization"]), 1), "resets_at": w.get("resetsAt")})
    if wins:
        db.kv_set("agent_usage.claude", json.dumps({"windows": wins, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                                    "source": "上一次调用 Claude Code 时的记录"}))


def usage(pid: str) -> dict | None:
    """Share of the subscription's rate-limit windows already used, where the tool reports it (read from files the
    tool writes or from our own previous call: checking never spends quota). None = not reported by this tool."""
    if pid == "codex":
        return _codex_usage()
    if pid == "claude":
        from . import db
        v = db.kv_get("agent_usage.claude")
        try:
            return json.loads(v) if v else None
        except ValueError:
            return None
    return None


# ------------------------------------------------------------------ one headless call

_sems: dict[str, threading.Semaphore] = {}


def _sem(pid: str) -> threading.Semaphore:
    return _sems.setdefault(pid, threading.Semaphore(1))   # one call per tool at a time: subscriptions rate-limit


LANE_SLOTS = 3   # a lane (translation) runs a few short calls side by side, apart from the explanations


def _lane(pid: str, lane: str) -> threading.Semaphore:
    return _sems.setdefault(f"{pid}:{lane}", threading.Semaphore(LANE_SLOTS))


def _extract_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = text.find(opener), text.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(text[i:j + 1])
            except ValueError:
                continue
    raise AgentError("模型没有返回合法的 JSON")


THREAD_TURNS = 12   # a paper's conversation starts over after this many questions (its context only grows)


def _thread_state(tool: str, thread: str) -> tuple[str, dict]:
    from . import db
    k = f"ai_thread:{tool}:{thread}"
    try:
        return k, json.loads(db.kv_get(k) or "{}")
    except ValueError:
        return k, {}


def run(prompt: str, provider: str | None = None, *, model: str | None = None, schema: dict | None = None,
        timeout: int = 600, files: dict[str, str] | None = None, strict: bool = False,
        thread: str | None = None, lane: str | None = None) -> dict:
    """Run one prompt without tools that can change anything. `files` are written into the scratch folder (the
    paper's full text, say) so agentic CLIs can read them instead of receiving one huge prompt. With `schema`, the
    answer is parsed JSON (enforced by the CLI where it supports a schema).

    `thread` (a paper id, say): Codex and Claude Code continue one conversation per thread, in a folder of its own,
    so a second question about the same paper does not read the paper again. Other tools start fresh each time.

    `lane` (CLI tools and APIs): queue in that lane, up to LANE_SLOTS calls at once, instead of one call per tool."""
    from . import config
    if not config.load().get("ai_enabled"):
        raise AgentError("AI 功能没有开启（设置 → AI 工具）")
    p = pick(provider, strict)
    spec = BY_ID[p["id"]]
    model = model or model_for(p["id"])
    if model and not MODEL_RE.match(model):
        raise AgentError("bad model name")
    if spec.kind in ("http", "api"):
        if files:
            prompt = "\n\n".join(f"<file name=\"{k}\">\n{v}\n</file>" for k, v in files.items()) + "\n\n" + prompt
        if schema and spec.kind == "api":   # JSON mode needs the word JSON in the prompt, and the schema is not enforced
            prompt += "\n\n只输出符合下面 JSON Schema 的 JSON，不要其他文字：\n" + json.dumps(schema, ensure_ascii=False)
        t0 = time.time()
        with _lane(spec.id, lane) if lane and spec.kind == "api" else _sem(spec.id):
            text = _run_http(spec, prompt, model, schema, timeout)
        return _finish(p, model, text, schema, time.time() - t0)
    t0, base_prompt = time.time(), prompt
    keep = thread if thread and spec.id in ("codex", "claude") else None
    if keep:
        from . import config as _cfg, db
        folder = _cfg.DATA / "ai" / hashlib.sha1(keep.encode()).hexdigest()[:16]
        folder.mkdir(parents=True, exist_ok=True)
        place = contextlib.nullcontext(str(folder))
        skey, st = _thread_state(spec.id, keep)
        resume = st.get("id") if st.get("id") and st.get("model") == model and st.get("n", 0) < THREAD_TURNS else None
        new_id = None if resume or spec.id != "claude" else str(uuid.uuid4())
    else:
        place, resume, new_id = tempfile.TemporaryDirectory(prefix="paperscroll-agent-"), None, None
    stale = False
    with (_lane(spec.id, lane) if lane else _sem(spec.id)), place as tmp:
        d = Path(tmp)
        for name, body in (files or {}).items():
            (d / Path(name).name).write_text(body, encoding="utf-8")
        if schema:
            prompt += "\n\n只输出符合下面 JSON Schema 的 JSON，不要其他文字：\n" + json.dumps(schema, ensure_ascii=False)
        args, stdin, outfile = _cli_args(spec, d, prompt, model, schema, resume=resume, new_id=new_id, keep=bool(keep))
        if outfile and outfile.exists():
            outfile.unlink()
        log.info("agent %s: %d prompt chars", spec.id, len(prompt))
        try:
            # no prompt on stdin: give it an empty one (agy waits on an open stdin forever)
            io = {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
            r = subprocess.run(_argv(p["path"], args), **io, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout, cwd=d, creationflags=NO_WINDOW,
                               env={**os.environ, "NO_COLOR": "1", "CI": "1"})
            # Google sometimes has no capacity for a model (measured: flash-low hung while flash-medium answered in
            # 38 s): try the next tier of the same family, then Antigravity's own default
            tried = {model}
            while spec.id == "antigravity" and model and _agy_never_ran(r.stdout or ""):
                fam = model.rsplit("-", 1)[0]
                nxt = next((k for k, _ in _agy_models() if k.startswith(fam + "-") and k not in tried
                            and not k.endswith("xhigh")), None)
                log.info("antigravity: no capacity for %s, retrying with %s", model, nxt or "the default model")
                i = args.index("--model")
                if nxt:
                    args[i + 1] = nxt
                else:
                    args = args[:i] + args[i + 2:]
                    args[args.index("--print-timeout") + 1] = "300s"
                model = nxt
                tried.add(nxt)
                r = subprocess.run(_argv(p["path"], args), **io, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=timeout, cwd=d, creationflags=NO_WINDOW,
                                   env={**os.environ, "NO_COLOR": "1", "CI": "1"})
        except subprocess.TimeoutExpired:
            raise AgentError(f"{spec.name} 超过 {timeout // 60} 分钟没有完成")
        out = ANSI.sub("", r.stdout or "")
        if outfile and outfile.exists():
            out = outfile.read_text(encoding="utf-8", errors="replace")
        if r.returncode != 0 and not out.strip():
            if resume:   # the conversation is gone (deleted, expired): start a new one (below, outside the lock)
                db.kv_set(skey, "{}")
                stale = True
            else:
                err = ANSI.sub("", r.stderr or "").strip().splitlines()
                raise AgentError(f"{spec.name} 出错（{r.returncode}）：" + (err[-1][:200] if err else "无输出"))
        if stale:
            text = structured = None
        else:
            text, structured = _parse_cli(spec, out)
        if keep and not stale:
            m = re.search(r'"thread_id"\s*:\s*"([0-9a-fA-F-]{8,})"', r.stdout or "") if spec.id == "codex" else None
            sid = resume or new_id or (m.group(1) if m else None)
            if sid:
                db.kv_set(skey, json.dumps({"id": sid, "model": model, "n": (st.get("n", 0) if resume else 0) + 1}))
    if stale:
        return run(base_prompt, provider, model=model, schema=schema, timeout=timeout, files=files, strict=strict,
                   thread=thread)
    res = _finish(p, model, text, schema, time.time() - t0, structured)
    res["resumed"] = bool(resume)
    return res


def _cli_args(spec: Spec, d: Path, prompt: str, model: str | None, schema: dict | None, *,
              resume: str | None = None, new_id: str | None = None, keep: bool = False):
    """argv (without the executable), stdin, and the file the answer is written to (if any). keep: the session is
    saved so that `resume` can continue it later (see run's `thread`)."""
    m = ["--model", model] if model else []
    if spec.id == "codex":
        out = d / "_answer.txt"
        # low reasoning effort: explanations do not need long deliberation, and it uses far less of the quota
        if resume:   # `exec resume` has no -s/-C: read-only through the config (else config.toml's own sandbox)
            a = ["exec", "resume", resume, "--skip-git-repo-check", "--json", "-o", str(out),
                 "-c", "sandbox_mode=read-only", "-c", "model_reasoning_effort=low", *(["-m", model] if model else [])]
        else:
            a = ["exec", "--skip-git-repo-check", *([] if keep else ["--ephemeral"]), "-s", "read-only", "--color",
                 "never", "-C", str(d), "-o", str(out), "-c", "model_reasoning_effort=low",
                 *(["--json"] if keep else []), *(["-m", model] if model else [])]
        if schema:
            (d / "_schema.json").write_text(json.dumps(_strict(schema)), encoding="utf-8")
            a += ["--output-schema", str(d / "_schema.json")]
        return a + ["-"], prompt, out
    if spec.id == "claude":
        # stream-json: the stream also carries Claude's rate-limit windows (shown in settings as the quota left)
        sess = ["--resume", resume] if resume else ["--session-id", new_id] if new_id else ["--no-session-persistence"]
        a = ["-p", "--output-format", "stream-json", "--verbose", *sess, "--strict-mcp-config",
             "--tools", "Read,Grep,Glob", "--permission-mode", "default", *m]
        if schema and not (WIN and str(_which(spec.bins) or "").lower().endswith((".cmd", ".bat"))):
            a += ["--json-schema", json.dumps(schema)]   # not through cmd.exe: its quoting of JSON is unreliable
        return a, prompt, None
    if spec.id == "trae":   # `traecli exec`: Codex's flags (docs.trae.cn/cli_command-line-parameters); "-" = stdin
        out = d / "_answer.txt"
        a = ["exec", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "-a", "never", "--color", "never",
             "-C", str(d), "-o", str(out), *(["-m", model] if model else [])]
        if schema:
            (d / "_schema.json").write_text(json.dumps(_strict(schema)), encoding="utf-8")
            a += ["--output-schema", str(d / "_schema.json")]
        return a + ["-"], prompt, out
    if spec.id in ("gemini", "qwen"):     # stdin is prepended to -p
        return ["--output-format", "json", "--approval-mode", "default", *m, "-p", "按上面的要求作答。"], prompt, None
    # CLIs that take the prompt as an argument: put it in a file instead (no long or untrusted text on a command line)
    (d / "_prompt.md").write_text(prompt, encoding="utf-8")
    msg = "Read the file _prompt.md in the current directory and do exactly what it asks. Do not modify any files."
    if spec.id == "antigravity":   # -p needs its prompt attached (-p=...); --sandbox restricts its terminal
        # without --print-timeout agy retries "no capacity" (HTTP 503) forever; after it, the answer so far comes back
        # with the error, and run() tries once more with the default model
        a = ["--output-format", "json", "--effort", "low", "--sandbox", "--disable-slash-commands",
             "--print-timeout", "60s" if model else "300s", *m]
        if schema:
            (d / "_schema.json").write_text(json.dumps(schema), encoding="utf-8")
            a += ["--json-schema", str(d / "_schema.json")]
        return a + ["-p=" + msg], None, None
    if spec.id == "cursor":
        return ["-p", "--output-format", "json", *m, msg], None, None
    if spec.id == "opencode":
        return ["run", *m, msg], None, None
    raise AgentError(f"{spec.name} 还不支持后台调用")


def _agy_never_ran(out: str) -> bool:
    """agy failed without the model producing a single token: Google had no capacity for that model (HTTP 503,
    reported either as such or only as the print timeout), as opposed to a slow but working answer."""
    if "No capacity available" in out:
        return True
    try:
        j = json.loads(out[out.find("{"):])
    except ValueError:
        return False
    return j.get("status") != "SUCCESS" and not (j.get("usage") or {}).get("total_tokens")


def _strict(schema: dict) -> dict:
    """Codex/OpenAI structured outputs want additionalProperties:false and every property required."""
    s = dict(schema)
    if s.get("type") == "object":
        props = {k: _strict(v) for k, v in s.get("properties", {}).items()}
        s.update(properties=props, required=list(props), additionalProperties=False)
    elif s.get("type") == "array" and isinstance(s.get("items"), dict):
        s["items"] = _strict(s["items"])
    return s


def _parse_cli(spec: Spec, out: str):
    """(text, structured or None) from a CLI's stdout."""
    if spec.id == "claude":     # stream-json: one event per line
        j = None
        for line in out.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "rate_limit_event":
                _save_claude_usage(ev.get("rate_limit_info") or {})
            elif ev.get("type") == "result":
                j = ev
        if j is None:
            raise AgentError("Claude Code 没有返回结果")
        if j.get("is_error"):
            raise AgentError(f"Claude Code：{str(j.get('result') or j.get('subtype'))[:200]}")
        return str(j.get("result") or ""), j.get("structured_output")
    if spec.id == "antigravity":
        try:
            j = json.loads(out[out.find("{"):])
        except ValueError:
            raise AgentError("Antigravity 没有返回结果")
        if j.get("status") != "SUCCESS":
            raise AgentError(f"Antigravity：{str(j.get('error') or j.get('status'))[:200]}")
        return str(j.get("response") or ""), j.get("structured_output")   # with --json-schema: the parsed answer
    if spec.id in ("gemini", "qwen", "cursor"):
        try:
            j = json.loads(out[out.find("{"):])
        except (ValueError, IndexError):
            return out.strip(), None
        if j.get("is_error"):
            raise AgentError(f"{spec.name}：{str(j.get('result') or j.get('subtype'))[:200]}")
        if isinstance(j.get("error"), dict):
            raise AgentError(f"{spec.name}：{j['error'].get('message', '')[:200]}")
        return str(j.get("result") or j.get("response") or ""), j.get("structured_output")
    return out.strip(), None


API_ERRORS = {401: "API key 无效", 402: "账户余额不足", 422: "请求参数不对", 429: "请求太频繁，稍后再试",
              500: "服务出错，稍后再试", 503: "服务繁忙，稍后再试"}


def _run_http(spec: Spec, prompt: str, model: str | None, schema: dict | None, timeout: int) -> str:
    if not model:
        raise AgentError(f"{spec.name} 里还没有模型")
    if spec.id == "ollama":
        body = {"model": model, "stream": False, "messages": [{"role": "user", "content": prompt}]}
        if schema:
            body["format"] = schema
        r = httpx.post(spec.url + "/api/chat", json=body, timeout=timeout)
        r.raise_for_status()
        return r.json()["message"]["content"]
    body = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    if spec.kind == "api":
        if schema:   # JSON mode; run() has put the schema into the prompt
            body["response_format"] = {"type": "json_object"}
        try:
            r = httpx.post(spec.url + "/chat/completions", json=body, timeout=timeout,
                           headers={"Authorization": f"Bearer {_api_key(spec)}"})
        except httpx.TimeoutException:
            raise AgentError(f"{spec.name} 超过 {timeout // 60} 分钟没有回答")
        except httpx.HTTPError as e:
            raise AgentError(f"连不上 {spec.name}：{type(e).__name__}")
        if r.status_code != 200:
            try:
                msg = r.json().get("error", {}).get("message", "")
            except ValueError:
                msg = r.text
            raise AgentError(f"{spec.name}：{API_ERRORS.get(r.status_code, f'出错（{r.status_code}）')} {msg[:150]}".strip())
        return r.json()["choices"][0]["message"]["content"] or ""
    r = httpx.post(spec.url + "/v1/chat/completions", json=body, timeout=timeout)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _finish(p: dict, model: str | None, text: str, schema: dict | None, secs: float, structured=None) -> dict:
    """structured: the answer the CLI already validated against the schema; used before parsing the text."""
    res = {"provider": p["id"], "provider_name": p["name"], "model": model, "text": text.strip(),
           "seconds": round(secs, 1)}
    if schema:
        res["json"] = structured if structured is not None else _extract_json(text)
    return res


# ------------------------------------------------------------------ background jobs (the phone polls)

JOBS: dict[str, dict] = {}
_jobs_lock = threading.Lock()


def submit(kind: str, fn, *args, **kw) -> str:
    jid = uuid.uuid4().hex[:12]
    job = {"id": jid, "kind": kind, "state": "running", "started": time.time(), "result": None, "error": None}
    with _jobs_lock:
        for k in [k for k, v in JOBS.items() if time.time() - v["started"] > 3600]:   # forget hour-old jobs
            JOBS.pop(k, None)
        JOBS[jid] = job

    def work():
        try:
            job["result"] = fn(*args, **kw)
            job["state"] = "done"
        except AgentError as e:
            job.update(state="error", error=str(e))
        except Exception as e:      # a CLI crashed in an unexpected way: report it, keep the server up
            log.exception("agent job %s failed", kind)
            job.update(state="error", error=f"{type(e).__name__}: {str(e)[:200]}")
        job["seconds"] = round(time.time() - job["started"], 1)

    threading.Thread(target=work, daemon=True, name=f"agent-{kind}").start()
    return jid


def self_test(provider: str) -> dict:
    """A tiny structured call: proves the CLI runs headless, is signed in, and returns parsable JSON."""
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}, "model": {"type": "string"}}}
    r = run("这是 PaperScroll 的连通性测试。返回 ok=true，model 填你自己的模型名（不知道就写 unknown）。",
            provider, schema=schema, timeout=180, strict=True)
    if r.get("json", {}).get("ok") is not True:
        raise AgentError("返回内容不对：" + r["text"][:120])
    return r
