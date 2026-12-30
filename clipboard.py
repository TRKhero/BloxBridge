"""Notices new text on the Windows clipboard, and picks out replies that hold scripts."""
import ctypes, re, sys
from ctypes import wintypes

PATH = r"\s*(?:--|#)?\s*(?:src/(?:server|client|shared)/[\w ./-]+\.lua[u]?|NOTES\.md)"


def number():
    """Changes every time something is copied."""
    return ctypes.windll.user32.GetClipboardSequenceNumber() if sys.platform == "win32" else 0


def read():
    if sys.platform != "win32":
        return ""
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    user.GetClipboardData.restype = wintypes.HANDLE
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = [wintypes.HANDLE]
    kernel.GlobalLock.restype = ctypes.c_void_p
    if not user.OpenClipboard(None):
        return ""
    try:
        handle = user.GetClipboardData(13)  # Unicode text
        pointer = kernel.GlobalLock(handle) if handle else None
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel.GlobalUnlock(handle)
    finally:
        user.CloseClipboard()


def reply(text):
    """The text as a reply with code blocks, or "" if it holds no script."""
    text = text.replace("\r\n", "\n")
    blocks = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    if any(re.match(PATH, b.replace("\\", "/")) for b in blocks):
        return text
    if not blocks and re.match(PATH, text.replace("\\", "/")):  # a code block's own Copy button
        return f"```lua\n{text.rstrip()}\n```"
    return ""
