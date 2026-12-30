"""Run several Claude Code agents at once and follow their progress and tokens."""
import base64, difflib, json, os, shutil, subprocess, threading, time, uuid
from pathlib import Path

KINDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
CAMEL = ("inputTokens", "outputTokens", "cacheCreationInputTokens", "cacheReadInputTokens")


ASK = ("If you need a decision or information from the user, stop and end your reply with a line "
       "starting QUESTION: followed by one clear question and the choices. You will get the answer next.")


STUDIO = "mcp__Roblox_Studio,mcp__robloxstudio,mcp__plugin_roblox-studio_windows"


def zero():
    return dict.fromkeys(KINDS, 0)


class Agents:
    def __init__(self, root, command=None):
        self.file, self.backups = Path(root) / "agents.json", Path(root) / "agents"
        self.command, self.lock, self.running = command, threading.RLock(), {}
        try:
            self.all = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            self.all = {}
        self.config = Path(root) / "agents_config.json"
        try:
            self.settings = json.loads(self.config.read_text("utf-8"))
        except (OSError, ValueError):
            self.settings = {"auto": False, "memory": {}, "checks": {}}
        for a in self.all.values():
            if a["status"] in ("working", "queued"):
                a["status"] = "interrupted"

    def save(self):
        with self.lock:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps(self.all), "utf-8")

    def start(self, name, game, category, model, prompt, studio=False, later=False, limit=0):
        key = uuid.uuid4().hex[:8]
        if not prompt.strip():
            raise ValueError("Type a task for the agent")
        if model not in ("", "opus", "sonnet", "haiku"):
            raise ValueError("Unknown model")
        with self.lock:
            self.all[key] = {"id": key, "name": name.strip() or prompt.strip()[:30], "game": game,
                             "category": category.strip() or "General", "model": model, "session": "",
                             "status": "new", "doing": "", "log": [], "total": zero(), "live": {},
                             "seconds": 0, "since": 0, "studio": bool(studio), "task": prompt, "limit": int(limit or 0), "created": time.time(), "files": [], "before": ""}
        if later:
            self.all[key]["status"] = "todo"
            self.save()
            return key
        try:
            self.send(key, prompt)
        except Exception:
            del self.all[key]
            raise
        return key

    def setup(self, game, memory, checks, auto, most=1):
        with self.lock:
            self.settings["most"] = max(1, min(6, int(most)))
            self.settings["memory"][game], self.settings["checks"][game] = memory, checks
            self.settings["auto"] = bool(auto)
            self.config.parent.mkdir(parents=True, exist_ok=True)
            self.config.write_text(json.dumps(self.settings), "utf-8")
        self.dispatch()

    def blocked(self, a):
        """One agent edits a game at a time, one uses Studio at a time, and one in all unless the user allows more."""
        busy = [self.all[k] for k in self.running]
        return len(busy) >= self.settings.get("most", 1) or any(b["game"] == a["game"] or (a.get("studio") and b.get("studio")) for b in busy)

    def send(self, key, prompt):
        """A task or answer from the user."""
        with self.lock:
            a = self.all[key]
            if key in self.running or a["status"] == "queued":
                raise ValueError("This agent is still working. Wait or press Stop")
            a.update(checks_left=2, check="")
            self.submit(key, prompt)

    def submit(self, key, prompt):
        with self.lock:
            a = self.all[key]
            if self.blocked(a):
                a.update(status="queued", pending=prompt, doing="Waiting for its turn", question="")
                self.save()
            else:
                self.launch(key, prompt)

    def dispatch(self):
        with self.lock:
            waiting = [a for a in self.all.values() if a["status"] == "queued"]
            if self.settings.get("auto"):
                waiting += [a for a in self.all.values() if a["status"] == "todo"]
            for a in sorted(waiting, key=lambda a: (a["status"] == "todo", a.get("created", 0))):
                if not self.blocked(a):
                    try:
                        if a["status"] == "todo":
                            a.update(checks_left=2, check="")
                        self.launch(a["id"], a["pending"] if a["status"] == "queued" else a["task"])
                    except Exception as error:
                        a["status"] = "failed"
                        self.note(a, f"Couldn't start: {error}")

    def launch(self, key, prompt):
        with self.lock:
            a = self.all[key]
            exe = self.command or ([shutil.which("claude")] if shutil.which("claude") else None)
            if not exe:
                raise ValueError("Claude Code isn't installed. Install it, run 'claude' once to sign in, then reopen BloxBridge")
            args = exe + ["-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits",
                          "--append-system-prompt", ASK]
            args += ["--resume", a["session"]] if a["session"] else []
            args += ["--model", a["model"]] if a["model"] else []
            # without Studio tools, skip the user's own tool servers (mail, drive...): safer and far fewer tokens
            args += ["--allowedTools", STUDIO] if a.get("studio") else ["--strict-mcp-config"]
            source = Path(a["game"]) / "src"
            if source.is_dir():  # a copy of the scripts from before this task
                copy = self.backups / f"{key}-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
                shutil.copytree(source, copy)
                if not a.get("before"):  # kept until the changes are accepted or undone
                    a["before"], a["files"] = str(copy), []
            process = subprocess.Popen(args, cwd=a["game"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.running[key] = process
            a.update(status="working", doing="Starting", since=time.time(), live={}, question="", said="", used=0, over=False)
            self.note(a, "Task: " + prompt.strip())
            memory = self.settings["memory"].get(a["game"], "").strip()
            if memory and not a["session"]:
                prompt = f"Notes about this game:\n{memory}\n\nYour task:\n{prompt}"
        threading.Thread(target=self.follow, args=(key, process, prompt), daemon=True).start()
        self.save()

    def note(self, a, text):
        a["log"] = (a["log"] + [f"{time.strftime('%H:%M:%S')}  {text[:1500]}"])[-300:]

    def follow(self, key, process, prompt):
        a, finished = self.all[key], None
        try:
            process.stdin.write(prompt)
            process.stdin.close()
        except OSError:
            pass
        for line in process.stdout:
            try:
                with self.lock:
                    try:
                        event = json.loads(line)
                        kind = event.get("type")
                    except (ValueError, AttributeError):
                        if line.strip():
                            self.note(a, line.strip())
                        continue
                    a["session"] = event.get("session_id") or a["session"]
                    for server in event.get("mcp_servers") or []:
                        self.note(a, f"Tool server {server.get('name')}: {server.get('status')}")
                    if kind == "assistant":
                        self.read(a, event["message"])
                        used = sum(u[k] for u in a["live"].values() for k in KINDS[:3])
                        if a.get("limit") and used > a["limit"] and not a.get("over"):
                            a["over"] = True
                            self.note(a, f"Token limit of {a['limit']:,} reached, so it was stopped")
                            self.stop(key)
                    elif kind == "user":
                        content = event["message"].get("content")
                        for block in content if isinstance(content, list) else []:
                            inner = block.get("content")
                            for part in inner if isinstance(inner, list) else []:
                                if part.get("type") == "image":
                                    self.picture(key, part.get("source") or {})
                            if block.get("is_error"):
                                self.note(a, "Problem: " + str(block.get("content"))[:300])
                    elif kind == "result":
                        finished = not event.get("is_error")
                        self.count(a, event)
                        said = a["said"] = str(event.get("result") or "")
                        if "QUESTION:" in said:
                            a["question"] = said.rsplit("QUESTION:", 1)[1].strip()[:1500]
                        for denied in event.get("permission_denials") or []:
                            self.note(a, f"Not allowed: {denied.get('tool_name')}")
            except Exception as error:  # one odd event must not lose the agent
                self.note(a, f"Couldn't read an update: {error}")
        process.wait()
        with self.lock:
            for usage in a["live"].values():  # no final count arrived (stopped or failed)
                for k in KINDS:
                    a["total"][k] += usage[k]
            a["live"] = {}
            a["seconds"] += time.time() - a["since"]
            if a["status"] == "working":
                a["status"] = ("waiting for you" if a.get("question") else "done") if finished else "failed"
            a["doing"], a["since"], a["ended"] = "", 0, time.time()
            self.running.pop(key, None)
            self.check(key)
            self.dispatch()
        self.save()

    def check(self, key):
        """After a task, make the agent test it against the game's checklist (twice at most)."""
        a = self.all[key]
        rules = self.settings["checks"].get(a["game"], "").strip()
        if not rules or a["status"] != "done":
            return
        said = a.get("said", "")
        if "CHECK: PASS" in said:
            a["check"] = "Passed"
        elif a.get("checks_left", 0) > 0:
            a["checks_left"] -= 1
            self.submit(key, "Check your work against this list and fix anything that fails. Say what you could not test. "
                        f"End with CHECK: PASS or CHECK: FAIL and the reason.\n{rules}")
        else:
            a.update(check="Failed", status="waiting for you",
                     question="The checklist did not pass. " + said[-600:])

    def picture(self, key, source):
        if source.get("data") and source.get("media_type") in ("image/png", "image/jpeg"):
            self.backups.mkdir(parents=True, exist_ok=True)
            (self.backups / f"{key}.shot").write_text(f"data:{source['media_type']};base64,{source['data']}")

    def proof(self, key):
        with self.lock:
            a = self.all[key]
            shot = self.backups / f"{key}.shot"
            return {"summary": a.get("said") or "No summary yet", "check": a.get("check") or "Not checked",
                    "files": [name for name, _, _ in self.changes(a)],
                    "errors": [line for line in a["log"] if "Problem: " in line][-5:],
                    "shot": shot.read_text() if shot.is_file() else ""}

    def read(self, a, message):
        if message.get("usage") and message.get("id"):  # repeated ids replace, never add twice
            a["live"][message["id"]] = {k: message["usage"].get(k) or 0 for k in KINDS}
        for block in message.get("content") or []:
            if block.get("type") == "text" and block["text"].strip():
                self.note(a, block["text"].strip())
            elif block.get("type") == "tool_use":
                given = block.get("input") or {}
                what = next((str(given[k]) for k in ("file_path", "description", "command", "pattern", "url") if given.get(k)), "")
                a["doing"] = f"{block['name']} {what}"[:200]
                if block["name"] in ("Edit", "Write", "MultiEdit") and given.get("file_path"):
                    self.touch(a, given["file_path"])
                self.note(a, "→ " + a["doing"])
                for todo in given.get("todos") or []:
                    self.note(a, f"   [{todo.get('status')}] {todo.get('content')}")

    def touch(self, a, path):
        game = Path(a["game"]).resolve()
        full = (game / path).resolve()
        if full.is_relative_to(game / "src"):  # only scripts can be reviewed and undone
            name = full.relative_to(game / "src").as_posix()
            if name not in a.setdefault("files", []):
                a["files"].append(name)

    def changes(self, a):
        """(name, old text or None, new text or None) for each script this agent changed."""
        def read(p):
            return p.read_text("utf-8", "replace") if p.is_file() else None
        out = []
        for name in a.get("files", []) if a.get("before") else []:
            old, new = read(Path(a["before"]) / name), read(Path(a["game"]) / "src" / name)
            if old != new:
                out.append((name, old, new))
        return out

    def diff(self, key):
        with self.lock:
            a = self.all[key]
            text = []
            for name, old, new in self.changes(a):
                text += difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(),
                                             "before/" + name, "now/" + name, lineterm="")
            shared = {f for k, b in self.all.items() if k != key and b["game"] == a["game"] and b.get("before")
                      for f in b.get("files", [])} & set(a.get("files", []))
        warning = f"Another agent also changed: {', '.join(sorted(shared))}\n\n" if shared else ""
        return warning + ("\n".join(text) or "No script changes to show.")

    def finish(self, key, undo):
        """Accept the changes, or put this agent's scripts back as they were."""
        with self.lock:
            a = self.all[key]
            if key in self.running:
                raise ValueError("Stop the agent first")
            if undo:
                for name, old, _ in self.changes(a):
                    target = Path(a["game"]) / "src" / name
                    if old is None:
                        target.unlink(missing_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes((Path(a["before"]) / name).read_bytes())
            if not undo:  # remembered for later agents
                memory = self.settings["memory"].get(a["game"], "")
                line = f"Done: {a['name']} ({', '.join(a.get('files', [])) or 'no script changes'})"
                self.settings["memory"][a["game"]] = (memory + "\n" + line).strip()[-4000:]
                self.config.parent.mkdir(parents=True, exist_ok=True)
                self.config.write_text(json.dumps(self.settings), "utf-8")
            a.update(files=[], before="", status="done", question="")
            self.note(a, "You undid the changes" if undo else "You accepted the changes")
        self.save()

    def begin(self, key):
        if self.all[key]["status"] != "todo":
            raise ValueError("This task has already started")
        self.send(key, self.all[key]["task"])

    def count(self, a, event):
        models = (event.get("modelUsage") or {}).values()  # includes subagents
        usage = event.get("usage") or {}
        run = {k: sum(m.get(c) or 0 for m in models) if models else usage.get(k) or 0 for k, c in zip(KINDS, CAMEL)}
        for k in KINDS:
            a["total"][k] += run[k]
        a["live"] = {}

    def stop(self, key):
        with self.lock:
            if self.all.get(key, {}).get("status") == "queued":
                self.all[key]["status"] = "stopped"
            process = self.running.get(key)
            if not process:
                return
            self.all[key]["status"] = "stopped"
        if os.name == "nt":  # also ends what the agent started
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            process.terminate()

    def stop_all(self):
        self.settings["auto"] = False
        for a in self.all.values():
            if a["status"] == "queued":
                a["status"] = "interrupted"
        for key in list(self.running):
            self.stop(key)

    def remove(self, key):
        with self.lock:
            if key in self.running:
                raise ValueError("Stop the agent first")
            self.all.pop(key, None)
        self.save()

    def view(self):
        with self.lock:
            out = []
            for a in self.all.values():
                tokens = {k: a["total"][k] + sum(u[k] for u in a["live"].values()) for k in KINDS}
                seconds = a["seconds"] + (time.time() - a["since"] if a["since"] else 0)
                out.append({"question": a.get("question", ""), "said": a.get("said", ""), **{k: a[k] for k in ("id", "name", "game", "category", "model", "status", "doing", "log")},
                            "tokens": tokens, "seconds": int(seconds), "changed": len(self.changes(a))})  # refused edits don't count
            return out
