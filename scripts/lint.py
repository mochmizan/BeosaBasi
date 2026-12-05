"""Portable lint: ruff for python apps, eslint for web, and repo invariants."""

import ipaddress
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_APPS = ["apps/api", "apps/worker"]
# eval/ has no package of its own; it borrows the worker venv for pytest/ruff.
EVAL_DIR = "eval"
EVAL_VENV_OWNER = "apps/worker"

AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".opus", ".mp4", ".webm")
SKIP_CONTENT_SCAN_BASENAMES = {"uv.lock", "package-lock.json", "requirements.lock"}
SKIP_CONTENT_SCAN_EXTS = (".png",)
IPV4_RE = re.compile(
    r"(?<![\d.])(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
    r"(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}(?![\d.])"
)
ALLOWED_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
)
TRYCLOUDFLARE_RE = re.compile(r"https://[a-z0-9-]+\." + r"trycloudflare\.com")
WIN_USER_PATH_RE = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}[^\\\"'/\s]+")
HOME_USER_PATH_RE = re.compile(r"/home/" + r"[a-zA-Z0-9._-]+/")
TOKEN_PATTERNS = (
    ("HF token", re.compile(r"hf_" + r"[A-Za-z0-9]{20,}")),
    ("GitHub token", re.compile(r"gh[po]_" + r"[A-Za-z0-9]{20,}")),
    ("AWS access key", re.compile(r"AKIA" + r"[0-9A-Z]{16}")),
    ("private key", re.compile(r"BEGIN [A-Z ]*PRIVATE" + r" KEY")),
)
CUT_WEB_PATTERNS = ("PrivacyConsent", "/auth/google", "/api/consents")
PRUNED_DOC_PATHS = {
    "PRD.md", "docs/PRD.md", "spec/PRD.md",
    "TICKETS.md", "docs/TICKETS.md", "spec/TICKETS.md",
}
MAX_AGENTS_MD_BYTES = 1024


def venv_python(app_dir):
    cand = os.path.join(app_dir, ".venv", "Scripts" if os.name == "nt" else "bin",
                         "python" + (".exe" if os.name == "nt" else ""))
    return cand if os.path.exists(cand) else None


def run(cmd, cwd):
    print(f"+ {' '.join(cmd)}  (cwd={os.path.relpath(cwd, ROOT)})")
    # .cmd shims (npm/npx) need a shell on Windows.
    if os.name == "nt" and shutil.which(cmd[0]) is not None:
        return subprocess.run(cmd, cwd=cwd, shell=True).returncode
    return subprocess.run(cmd, cwd=cwd).returncode


def check_repo_invariants():
    """Enforce contract sync, no committed audio/secrets, and no cut auth/consent UI."""
    failures = []

    if run([sys.executable, os.path.join(ROOT, "scripts", "gen_client.py"), "--check"], ROOT) != 0:
        failures.append("contracts (gen_client --check)")

    git = shutil.which("git")
    if git and os.path.exists(os.path.join(ROOT, ".git")):
        res = subprocess.run([git, "ls-files"], cwd=ROOT, capture_output=True, text=True)
        if res.returncode == 0:
            tracked = [line.strip() for line in res.stdout.splitlines() if line.strip()]
            for rel in tracked:
                low = rel.lower()
                if rel in PRUNED_DOC_PATHS or rel.startswith("docs/privasi/"):
                    failures.append(f"pruned/duplicate doc tracked in git: {rel}")
                if rel.startswith("eval/data/") or low.endswith(AUDIO_EXTS):
                    failures.append(f"audio/data tracked in git: {rel}")
                base = os.path.basename(rel)
                if (
                    base == "BeosaBasi-HANDOVER.md"
                    or low.endswith((".pem", ".key"))
                    or (base == ".env" or (base.startswith(".env.") and base not in {".env.example", ".env.development"}))
                ):
                    failures.append(f"secret/env file tracked in git: {rel}")
                full = os.path.join(ROOT, rel)
                if (
                    os.path.isfile(full)
                    and base not in SKIP_CONTENT_SCAN_BASENAMES
                    and not low.endswith(SKIP_CONTENT_SCAN_EXTS)
                ):
                    try:
                        text = open(full, encoding="utf-8", errors="ignore").read()
                    except OSError:
                        continue
                    for label, pat in TOKEN_PATTERNS:
                        if pat.search(text):
                            failures.append(f"hardcoded {label} pattern in {rel}")
                    if TRYCLOUDFLARE_RE.search(text):
                        failures.append(f"hardcoded trycloudflare URL in {rel}")
                    if WIN_USER_PATH_RE.search(text) or HOME_USER_PATH_RE.search(text):
                        failures.append(f"local user directory path in {rel}")
                    for m in IPV4_RE.finditer(text):
                        addr = ipaddress.ip_address(m.group(0))
                        if not any(addr in net for net in ALLOWED_NETS):
                            failures.append(f"hardcoded public IPv4 {addr} in {rel}")
                            break

    agents_md = os.path.join(ROOT, "AGENTS.md")
    if os.path.isfile(agents_md) and os.path.getsize(agents_md) > MAX_AGENTS_MD_BYTES:
        failures.append(f"AGENTS.md exceeds {MAX_AGENTS_MD_BYTES} bytes ({os.path.getsize(agents_md)} B)")

    web_src = os.path.join(ROOT, "apps", "web", "src")
    if os.path.isdir(web_src):
        for dirpath, _dirs, files in os.walk(web_src):
            for fname in files:
                if not fname.endswith((".ts", ".tsx")):
                    continue
                fpath = os.path.join(dirpath, fname)
                rel = os.path.relpath(fpath, ROOT)
                text = open(fpath, encoding="utf-8", errors="ignore").read()
                for pat in CUT_WEB_PATTERNS:
                    if pat in text:
                        failures.append(f"cut login/consent remnant {pat!r} in {rel}")

    return failures


def main():
    failures = check_repo_invariants()
    for app in PY_APPS:
        d = os.path.join(ROOT, app)
        py = venv_python(d) or sys.executable
        if run([py, "-m", "ruff", "check", "."], d) != 0:
            failures.append(app + " (ruff)")

    eval_dir = os.path.join(ROOT, EVAL_DIR)
    eval_py = venv_python(os.path.join(ROOT, EVAL_VENV_OWNER)) or sys.executable
    if run([eval_py, "-m", "ruff", "check", "."], eval_dir) != 0:
        failures.append(EVAL_DIR + " (ruff)")

    web = os.path.join(ROOT, "apps", "web")
    if not os.path.isdir(os.path.join(web, "node_modules")):
        print("[lint] web: node_modules missing, run `make setup` with network first")
        failures.append("web (missing node_modules)")
    elif shutil.which("npm") is None:
        print("[lint] web: npm not found")
        failures.append("web (no npm)")
    elif run(["npm", "run", "lint"], web) != 0:
        failures.append("web (eslint)")

    if failures:
        print(f"[lint] FAILED for: {', '.join(failures)}")
        return 1
    print("[lint] all clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
