"""The download of the configurator: a product that starts with Docker alone.

The person gets a zip with scripts to start the product, to create the first
account and to stop it. The first start builds the product on their own
computer, in a container that runs the very commands the page shows, and
makes up its passwords there. So the server only writes a small text file per download: it builds
nothing, keeps nothing and never knows a password.
"""

from __future__ import annotations

import io
import re
import shlex
import zipfile
from pathlib import Path

FILES = Path(__file__).parent / "bundle_files"

#: Scripts of the zip, by the name they get there, and the file they are.
SCRIPTS = {
    "start.sh": "start.sh",
    "start.command": "start.sh",
    "start.cmd": "start.cmd",
    "stop.sh": "stop.sh",
    "stop.command": "stop.sh",
    "stop.cmd": "stop.cmd",
    "create-account.sh": "create-account.sh",
    "create-account.command": "create-account.sh",
    "create-account.cmd": "create-account.cmd",
}
SETUP = "setup/setup.sh"
LANGUAGES = ("en", "es")

# A fixed date, so the same product gives the same zip.
_DATE = (2026, 1, 1, 0, 0, 0)
_NAME_RE = re.compile(r"[a-z_][a-z0-9_]*")


def recipe(commands: list[str]) -> list[str]:
    """The page's commands, with the last one changed: a product made to be
    used is built for production, not started for development."""
    if not commands or commands[-1] != "splent product:derive --dev":
        raise ValueError("The commands do not end by deriving the product")
    return [*commands[:-1], "splent product:build --no-image"]


def _text(name: str, product: str) -> str:
    text = (FILES / name).read_text(encoding="utf-8")
    return text.replace("__PRODUCT__", product)


def build(product: str, commands: list[str], language: str = "en") -> bytes:
    """The zip of PRODUCT, which COMMANDS build."""
    if not _NAME_RE.fullmatch(product):
        raise ValueError(f"{product!r} is not a product name")
    lines = []
    for command in recipe(commands):
        # The commands hold names and versions from the index. Written word
        # by word, each quoted, nothing in them can be read as shell.
        lines.append(" ".join(shlex.quote(w) for w in command.split()))
    setup = _text("setup.sh", product).replace("__COMMANDS__", "\n".join(lines))
    language = language if language in LANGUAGES else "en"
    readme = "LEEME.txt" if language == "es" else "README.txt"

    files = {name: _text(source, product) for name, source in SCRIPTS.items()}
    files[SETUP] = setup
    files[readme] = _text(f"readme.{language}.txt", product)

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in sorted(files.items()):
            # Notepad and cmd.exe read Windows line endings; sh does not.
            if name.endswith((".cmd", ".txt")):
                text = text.replace("\r\n", "\n").replace("\n", "\r\n")
            info = zipfile.ZipInfo(f"{product}/{name}", _DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix, so the scripts keep their mode
            mode = 0o755 if name.endswith((".sh", ".command")) else 0o644
            info.external_attr = (0o100000 | mode) << 16
            archive.writestr(info, text.encode("utf-8"))
    return out.getvalue()
