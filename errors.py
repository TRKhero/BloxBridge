"""Collects Play test errors sent by the BloxBridge Studio plugin."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 34873


class Errors:
    def __init__(self, port=PORT):
        self.found, self.lock = {}, threading.Lock()  # message -> times seen
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                # Web pages can't send this header here without permission, which is never given.
                host = self.headers.get("Host", "").split(":")[0]
                size = int(self.headers.get("Content-Length") or 0)
                if self.headers.get("X-BloxBridge") != "1" or host not in ("127.0.0.1", "localhost") \
                        or not 0 < size <= 100_000:
                    return self.reply(403)
                try:
                    data = json.loads(self.rfile.read(size))
                    owner.add(data.get("messages", []), bool(data.get("reset")))
                except (ValueError, AttributeError, TypeError):
                    return self.reply(400)
                self.reply(204)

            def reply(self, code):
                self.send_response(code)
                self.end_headers()

            def log_message(self, *args):  # there is no console in the .exe
                pass

        class Server(ThreadingHTTPServer):
            allow_reuse_address = False  # on Windows, reuse would let two apps share the port

        self.server = Server(("127.0.0.1", port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, messages, reset=False):
        with self.lock:
            if reset:
                self.found.clear()
            for message in messages:
                text = str(message)[:2000]
                if text in self.found or len(self.found) < 30:
                    self.found[text] = self.found.get(text, 0) + 1

    def clear(self):
        self.add([], reset=True)

    def count(self):
        with self.lock:
            return len(self.found)

    def report(self):
        with self.lock:
            lines = [f"{m} (x{n})" if n > 1 else m for m, n in self.found.items()]
        if not lines:
            return ""
        return "These errors appeared when I tested in Roblox Studio. Please fix them:\n" + "\n".join(lines)
