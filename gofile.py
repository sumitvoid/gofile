#!/usr/bin/env python3
"""
GoFile Direct Share CLI

Interactive terminal tool with two modes (selected with Left/Right arrows):
  1. Upload File   -> Select a local file, upload to GoFile, get 1-click proxy link.
  2. Existing Link -> Paste a gofile.io/d/... link, get 1-click proxy link.
"""

import hashlib
import os
import re
import sys
import time
import urllib.parse
from typing import Any, Dict, List, Optional

import questionary
import requests
from questionary import Style
from requests_toolbelt import MultipartEncoder, MultipartEncoderMonitor
from rich.align import Align
from rich.console import Console
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)
from rich.text import Text

console = Console()
UPLOAD_URL = "https://upload.gofile.io/uploadfile"
PROXY_BASE = os.environ.get(
    "GOFILE_WORKER_PROXY", "https://gofile.proxy-labs.workers.dev"
).rstrip("/")
BLUE = "#00b0ff"

GOFILE_USER_AGENT = os.environ.get(
    "GOFILE_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
)
GOFILE_LANGUAGE = os.environ.get("GOFILE_LANGUAGE", "en-US")
GOFILE_WT_SALT = os.environ.get("GOFILE_WT_SALT", "12af056dacea0b")
WT_WINDOW_SECONDS = 14400

# hovered item = gofile blue, everything else = grey
style = Style([
    ("qmark", f"fg:{BLUE} bold"),
    ("question", "bold"),
    ("pointer", f"fg:{BLUE} bold"),
    ("highlighted", f"fg:{BLUE} bold"),
    ("text", "fg:#9e9e9e"),
    ("answer", "fg:#00e676 bold"),
])

BANNER = [
    " ██████╗  ██████╗ ███████╗██╗██╗     ███████╗",
    "██╔════╝ ██╔═══██╗██╔════╝██║██║     ██╔════╝",
    "██║  ███╗██║   ██║█████╗  ██║██║     █████╗  ",
    "██║   ██║██║   ██║██╔══╝  ██║██║     ██╔══╝  ",
    "╚██████╔╝╚██████╔╝██║     ██║███████╗███████╗",
    " ╚═════╝  ╚═════╝ ╚═╝     ╚═╝╚══════╝╚══════╝",
]
SHADES = ["#0091ea", "#00a2f0", "#00b0ff", "#40c4ff", "#6fd3ff", "#9ee1ff"]


def banner() -> None:
    console.clear()
    t = Text()
    for line, c in zip(BANNER, SHADES):
        t.append(line + "\n", style=f"bold {c}")
    console.print(Align.center(t))
    console.print(Align.center(Text("  ▶  -SumitKumar  ", style="bold white on blue")))
    console.print(Align.center(Text("Direct 1-click file sharing via Gofile", style="dim")))
    console.print()


def human(n: float) -> str:
    for u in ["B", "KB", "MB", "GB", "TB"]:
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"


def fail(msg: object) -> None:
    console.print(
        Align.center(
            Panel(str(msg).strip()[-600:], title="Error", border_style="red", width=70)
        )
    )
    sys.exit(1)


def choose_mode() -> Optional[str]:
    """Select between uploading a file or converting an existing GoFile link."""
    return questionary.select(
        "Choose an option",
        choices=[
            questionary.Choice("Upload File", value="upload"),
            questionary.Choice("Existing Link", value="existing"),
        ],
        qmark="▶",
        style=style,
        pointer=">",
        use_indicator=False,
        instruction=" ",
    ).ask()


def choose_file(start: str) -> Optional[str]:
    """Arrow keys to move, Enter on a folder opens it, Enter on a file returns it."""
    cwd = os.path.abspath(start)
    while True:
        try:
            entries = sorted(os.scandir(cwd), key=lambda e: (not e.is_dir(), e.name.lower()))
        except PermissionError:
            parent = os.path.dirname(cwd)
            if parent == cwd:
                fail(f"Permission denied: {cwd}")
            cwd = parent
            continue
        entries = [e for e in entries if not e.name.startswith(".")]

        choices = []
        parent = os.path.dirname(cwd)
        if parent != cwd:
            choices.append(questionary.Choice(".. (go up)", value="UP"))
        for e in entries:
            if e.is_dir():
                choices.append(questionary.Choice(f"📁 {e.name}/", value="D:" + e.path))
            else:
                try:
                    size_label = human(e.stat().st_size)
                except OSError:
                    size_label = "unreadable"
                choices.append(
                    questionary.Choice(f"{e.name}   ({size_label})", value="F:" + e.path)
                )
        if not choices:
            console.print("[yellow]Empty folder.[/]")
            if parent == cwd:
                return None
            cwd = parent
            continue

        pick = questionary.select(
            f"Choose a file   {cwd}",
            choices=choices,
            qmark="📤",
            style=style,
            pointer=">",
            use_indicator=False,
            instruction=" ",
        ).ask()
        if pick is None:
            return None
        if pick == "UP":
            cwd = os.path.dirname(cwd)
        elif pick.startswith("D:"):
            cwd = pick[2:]
        else:
            return pick[2:]


def upload(path: str) -> dict:
    with Progress(
        SpinnerColumn(style=BLUE),
        TextColumn(f"[bold {BLUE}]Uploading"),
        BarColumn(bar_width=None, complete_style=BLUE, finished_style="green"),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as prog:
        with open(path, "rb") as fh:
            enc = MultipartEncoder(
                fields={"file": (os.path.basename(path), fh, "application/octet-stream")}
            )
            task = prog.add_task("up", total=enc.len)
            mon = MultipartEncoderMonitor(
                enc, lambda m: prog.update(task, completed=m.bytes_read)
            )
            r = requests.post(
                UPLOAD_URL,
                data=mon,
                headers={"Content-Type": mon.content_type},
                timeout=(15, None),
            )
            prog.update(task, completed=enc.len)
    r.raise_for_status()
    j = r.json()
    if j.get("status") != "ok":
        raise RuntimeError(j)
    return j["data"]


def extract_proxy_link(data: dict) -> str:
    """Build the 1-click proxy direct-download link from GoFile upload response."""
    code = data.get("parentFolderCode") or data.get("code")
    if not code and data.get("downloadPage"):
        m = re.search(r"gofile\.io/d/([^/?#\s]+)", data["downloadPage"], flags=re.IGNORECASE)
        if m:
            code = m.group(1)
    if not code:
        raise RuntimeError(f"Could not extract GoFile share code from response: {data}")
    return f"{PROXY_BASE}/{code}"


def parse_content_id(url: str) -> Optional[str]:
    candidate = (url or "").strip()
    if not candidate:
        return None
    m = re.search(r"gofile\.io/d/([^/?#\s]+)", candidate, flags=re.IGNORECASE)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9\-]+", candidate):
        return candidate
    return None


def _generate_website_token(account_token: str, window_offset: int = 0) -> str:
    window = int(time.time() // WT_WINDOW_SECONDS) + window_offset
    raw = f"{GOFILE_USER_AGENT}::{GOFILE_LANGUAGE}::{account_token}::{window}::{GOFILE_WT_SALT}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def resolve_existing_links(url: str, password: Optional[str] = None) -> List[str]:
    """Resolve an existing GoFile URL into 1-click proxy direct-download links."""
    content_id = parse_content_id(url)
    if not content_id:
        raise ValueError(f"Invalid GoFile URL or ID: {url!r}")

    # Primary: ask the worker JSON endpoint
    try:
        params: Dict[str, str] = {"url": f"https://gofile.io/d/{content_id}"}
        if password:
            params["p"] = password
        resp = requests.get(f"{PROXY_BASE}/", params=params, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        if "urls" in data and isinstance(data["urls"], list):
            return data["urls"]
        if "url" in data:
            return [data["url"]]
    except Exception:
        pass

    # Fallback: resolve directly via api.gofile.io
    acc = requests.post(
        "https://api.gofile.io/accounts",
        headers={"User-Agent": GOFILE_USER_AGENT, "Origin": "https://gofile.io"},
        timeout=20,
    )
    acc.raise_for_status()
    token = acc.json()["data"]["token"]

    params_api: Dict[str, Any] = {
        "contentFilter": "",
        "page": 1,
        "pageSize": 1000,
        "sortField": "createTime",
        "sortDirection": -1,
    }
    if password:
        params_api["password"] = hashlib.sha256(password.encode("utf-8")).hexdigest()

    for offset in (0, -1):
        res = requests.get(
            f"https://api.gofile.io/contents/{content_id}",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Website-Token": _generate_website_token(token, offset),
                "X-BL": GOFILE_LANGUAGE,
                "User-Agent": GOFILE_USER_AGENT,
                "Accept": "*/*",
                "Origin": "https://gofile.io",
                "Referer": "https://gofile.io/",
            },
            params=params_api,
            timeout=20,
        )
        res.raise_for_status()
        payload = res.json()
        if payload.get("status") == "ok":
            node = payload["data"]
            if node.get("type") == "file":
                return [f"{PROXY_BASE}/{content_id}"]
            children = list((node.get("children") or node.get("contents") or {}).values())
            files = [c for c in children if c.get("type") != "folder" and c.get("link")]
            if not files:
                raise RuntimeError("No downloadable files found in GoFile link.")
            return [
                f"{PROXY_BASE}/{content_id}"
                if idx == 0
                else f"{PROXY_BASE}/{content_id}/{urllib.parse.quote(f['name'], safe='')}"
                for idx, f in enumerate(files)
            ]
        if payload.get("status") == "error-notPremium" and offset == 0:
            continue
        raise RuntimeError(f"GoFile API error: {payload}")

    raise RuntimeError("Unable to resolve GoFile link.")


def show_links(links: List[str], heading: str = "✔ Direct Link Ready!") -> None:
    body = Text(f"{heading}\n\n", style="bold green")
    for idx, link in enumerate(links):
        if idx > 0:
            body.append("\n")
        body.append(link, style=f"bold underline {BLUE}")
    console.print(
        Align.center(
            Panel(
                Align.center(body),
                title="Direct Download Link",
                border_style="green",
                width=70,
            )
        )
    )


def handle_upload(path: Optional[str] = None) -> None:
    if path is None:
        path = choose_file(os.getcwd())
    if not path:
        console.print(Align.center(Text("Cancelled.", style=f"bold {BLUE}")))
        return
    if not os.path.isfile(path):
        fail(f"File not found: {path}")

    # safety: cookies.txt holds your login session
    if os.path.basename(path) == "cookies.txt":
        console.print("[bold red]⚠ cookies.txt contains your login session![/]")
        if not questionary.confirm("Really upload it?", default=False, style=style).ask():
            return

    try:
        data = upload(path)
        proxy_link = extract_proxy_link(data)
    except Exception as e:
        fail(f"Upload failed: {e}")

    show_links([proxy_link], heading="✔ Uploaded!")


def handle_existing(raw_url: Optional[str] = None) -> None:
    if raw_url is None:
        raw_url = questionary.text(
            "Paste GoFile URL or ID:", qmark="🔗", style=style
        ).ask()
    if not raw_url or not raw_url.strip():
        console.print(Align.center(Text("Cancelled.", style=f"bold {BLUE}")))
        return

    try:
        with console.status(f"[bold {BLUE}]Resolving direct link..."):
            links = resolve_existing_links(raw_url.strip())
    except Exception as e:
        fail(f"Failed to resolve link: {e}")

    show_links(links, heading="✔ Direct Link Ready!")


def main() -> None:
    banner()
    if len(sys.argv) > 1:
        arg = sys.argv[1]
        if os.path.isfile(arg):
            handle_upload(arg)
        else:
            handle_existing(arg)
        return

    mode = choose_mode()
    if mode is None:
        console.print(Align.center(Text("Cancelled.", style=f"bold {BLUE}")))
        return
    if mode == "upload":
        handle_upload()
    else:
        handle_existing()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        console.print("\n[bold blue]Cancelled.[/]")
