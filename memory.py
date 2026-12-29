"""Project memory: a change log every model reads, and only the scripts a request needs."""
import re
from datetime import datetime


def log(project, request, note):
    """One line per change, kept in LOG.md so new chats and other models know what happened."""
    path = project / "LOG.md"
    old = path.read_text("utf-8", "replace").splitlines() if path.is_file() else []
    line = f"- {datetime.now():%d/%m %H:%M} | {' '.join(request.split())[:100]} | {note[:200]}"
    path.write_text("\n".join((old + [line])[-200:]) + "\n", "utf-8")


def recent(project):
    path = project / "LOG.md"
    return "\n".join(path.read_text("utf-8", "replace").splitlines()[-15:]) if path.is_file() else ""


def outline(name, text):
    found = re.findall(r"\bfunction\s+([\w.:]+)|\b([\w.]+)\s*=\s*function\b", text)
    return f"{name} ({text.count(chr(10)) + 1} lines): {', '.join(a or b for a, b in found)[:300]}"


def requested(reply, unseen):
    """Listed-only files that a reply names, so the app can send them."""
    text = reply.replace("\\", "/")
    return {n for n in unseen
            if re.search(rf"(?<![\w.]){re.escape(n.split('/')[-1].split('.')[0])}(?!\w)", text)}


def pick(project, files, asked, limit, must=()):
    """Return (files to send in full, files only listed). Small projects are sent whole."""
    if sum(map(len, files.values())) <= limit:
        return list(files), []
    named = lambda name, text: re.search(rf"\b{re.escape(name.split('/')[-1].split('.')[0])}\b", text, re.I)
    full = [n for n in files if n == "NOTES.md" or n in must or named(n, asked)]
    needed = [n for n in files if n not in full and any(named(n, files[f]) for f in full if f != "NOTES.md")]
    newest = sorted(files, key=lambda n: (project / n).stat().st_mtime, reverse=True)
    size = sum(len(files[n]) for n in full)
    for name in needed + newest:
        if name not in full and size + len(files[name]) <= limit:
            full.append(name)
            size += len(files[name])
    return full, [n for n in files if n not in full]
