"""BloxBridge: get AI-written Roblox code into Studio."""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request, zipfile
from pathlib import Path
import webview
import base64, blender, core, errors, gitsync, ingame, skills

HOME = Path.home()
BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULT = HOME / "Documents" / "BloxBridge-project"
ROOT = HOME / "Documents" / "BloxBridge-backups"
PROJECT, BACKUPS = DEFAULT, ROOT / "BloxBridge-project"
CONFIG = ROOT / "settings.json"


def use(folder):
    """Work in this folder, with its own backups."""
    global PROJECT, BACKUPS
    folder = Path(folder).resolve()
    if folder == HOME.resolve() or folder in HOME.resolve().parents:
        raise ValueError("Choose your game's own folder")
    PROJECT = folder
    BACKUPS = ROOT / ("BloxBridge-project" if folder == DEFAULT.resolve() else
                      f"{folder.name}-{hashlib.sha1(str(folder).encode()).hexdigest()[:6]}")
    core.setup(PROJECT)
    BACKUPS.mkdir(parents=True, exist_ok=True)


def project_files():
    return sorted(p.name for p in PROJECT.glob("*.project.json"))


def project_file():
    found, chosen = project_files(), settings().get("projfile")
    return chosen if chosen in found else "default.project.json" if "default.project.json" in found else found[0]


def remember(**values):
    ROOT.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({**settings(), **values}))


def backup():
    core.snapshot(PROJECT, BACKUPS / f"v-{core.stamp()}")
APIS = {"OpenRouter": "https://openrouter.ai/api/v1", "Groq": "https://api.groq.com/openai/v1",
        "Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
        "Claude": "https://api.anthropic.com/v1", "OpenAI": "https://api.openai.com/v1", "Grok": "https://api.x.ai/v1",
        "DeepSeek": "https://api.deepseek.com/v1", "Ollama": "http://localhost:11434/v1", "LM Studio": "http://localhost:1234/v1", "Mistral": "https://api.mistral.ai/v1"}
RULES = """Scripts go in src/server/Name.server.luau, src/client/Name.client.luau or src/shared/Name.luau.
In Studio these become ServerScriptService.BloxBridge, StarterPlayer.StarterPlayerScripts.BloxBridge and ReplicatedStorage.BloxBridge.
So load a shared module with require(game:GetService("ReplicatedStorage"):WaitForChild("BloxBridge"):WaitForChild("Name")).
Keep NOTES.md updated with the game idea, decisions and next step."""
BLOCKS = """Reply with each new or changed file complete, in its own code block whose first line is -- followed by its path.
Always put code inside ``` marks, never as plain text. Explain in a few short lines.
To delete a file, write a line: DELETE path"""
PROMPT = f"""I use BloxBridge, which syncs your code into Roblox Studio. Keep working on my game as we were.
{RULES}
If you can make files, give me bloxbridge.zip holding a folder named bloxbridge with those paths (deletions go in bloxbridge/delete.txt).
If you can't, don't give me a script to run. {BLOCKS}
If I haven't asked for a change yet, just say you're ready."""


def files():
    data = PROJECT / "src" / "shared" / "Models"  # long lists of points: no use to the AI
    found = [p for p in sorted((PROJECT / "src").rglob("*.lua*")) if data not in p.parents] + [PROJECT / "NOTES.md"]
    return {p.relative_to(PROJECT).as_posix(): p.read_text("utf-8", "replace") for p in found if p.is_file()}


def pack():
    return "\n\n".join(f"```\n-- {name}\n{text}\n```" for name, text in files().items())


ASKING = 0


def confirm(title, message):
    global ASKING
    ASKING += 1  # the mascot shows it is waiting for an answer
    try:
        return webview.windows[0].create_confirmation_dialog(title, message)
    finally:
        ASKING -= 1


def check(root):
    """Reject empty or broken scripts before they reach Studio."""
    for path in root.rglob("*.luau"):
        if not path.read_bytes().strip():
            raise ValueError(f"{path.name} is empty")
        tool = BUNDLE / "luau-compile.exe"
        if tool.exists():
            run = subprocess.run([str(tool), "--null", str(path)], capture_output=True, text=True, creationflags=QUIET)
            if run.returncode:
                raise ValueError(f"{path.name} has a code error: {(run.stderr or run.stdout)[-200:]}")
    if settings().get("ask_apply"):
        names = [p.relative_to(root).as_posix() for p in sorted(root.rglob("*")) if p.is_file() and p.name != "delete.txt"]
        if (root / "delete.txt").is_file():
            names += ["DELETE " + x.strip() for x in (root / "delete.txt").read_text("utf-8-sig").splitlines() if x.strip()]
        if not confirm("Apply these changes?", "\n".join(names[:25]) + (f"\nand {len(names) - 25} more" if len(names) > 25 else "")):
            raise ValueError("you chose not to apply it")


HEADER = re.compile(r"^[ \t]*--[ \t]*(?:src[/\\](?:server|client|shared)[/\\][\w ./\\-]+\.luau|NOTES\.md)\b.*$", re.M)
CODE = re.compile(r"^\s*(?:local |function |return\b|end\b|for |if |while |else\b|--|[}{]|[\w.\[\]]+\s*=|[\w.:]+\(.*\)\s*$)")


def tidy(reply):
    """Some models leave out ``` marks on some or all files. Add them, so the code is applied and folded away."""
    # a path written just above its block belongs inside it
    reply = re.sub(rf"({HEADER.pattern})\s*\n([ \t]*```[^\n]*\n)", r"\2\1\n", reply, flags=re.M)
    out, text, inside = [], [], False
    for line in reply.split("\n"):
        mark = line.strip().startswith("```")
        if inside:
            out.append(line)
            inside = not mark
        elif not mark:
            text.append(line)
        elif line.strip() == "```" and HEADER.search("\n".join(text)):  # closing mark whose opening one is missing
            out.append(wrap("\n".join(text)).rstrip("\n"))
            text = []
        else:
            out += [wrap("\n".join(text)).rstrip("\n")] if text else []
            out.append(line)
            text, inside = [], True
    out += [wrap("\n".join(text))] if text else []
    return "\n".join(out)


def wrap(text):
    starts = [m.start() for m in HEADER.finditer(text)]
    if starts:
        files = [text[a:b].strip() for a, b in zip(starts, starts[1:] + [len(text)])]
        return text[:starts[0]] + "\n".join(f"```lua\n{f}\n```" for f in files) + "\n"
    lines = text.split("\n")
    code = [i for i, line in enumerate(lines) if CODE.match(line)]
    if len(code) < 8 or len(code) < 0.6 * sum(1 for line in lines[code[0]:code[-1] + 1] if line.strip()):
        return text
    a, b = code[0], code[-1] + 1
    return "\n".join(lines[:a] + ["```lua", "-- unnamed code"] + lines[a:b] + ["```"] + lines[b:])


def tidied(messages):
    return [{**m, "content": tidy(m["content"])} if m["role"] == "assistant" else m for m in messages]


def apply_reply(text):
    """Turn a text reply into a zip, so it gets the same checks and backup."""
    text = tidy(text)
    if text.count("```") % 2:
        raise ValueError("the reply is cut off. Ask the AI to send it again")
    changes = {}
    for block in re.findall(r"```[^\n]*\n(.*?)```", text, re.S):
        first, _, body = block.partition("\n")
        name = re.match(r"\s*(?:--|#|<!--)?\s*((?:src/(?:server|client|shared)/[\w ./-]+\.luau)|NOTES\.md)", first.replace("\\", "/"))
        if name and ".." not in name[1]:
            changes[name[1]] = body
    gone = re.findall(r"^\W*DELETE\s+(src/[\w ./-]+\.luau)", text.replace("\\", "/"), re.M)
    if gone:
        changes["delete.txt"] = "\n".join(gone)
    if not changes:
        raise ValueError("no script files found. Each code block needs its path on the first line")
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "reply.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name, body in changes.items():
                z.writestr("bloxbridge/" + name, body)
        core.apply_zip(path, PROJECT, BACKUPS, check)
    done = [n for n in changes if n != "delete.txt"] + [f"deleted {n}" for n in gone]
    return "Applied " + ", ".join(done)


def history():
    saves = sorted(BACKUPS.glob("v-*"), reverse=True)
    after, out = PROJECT, []
    read = lambda d: {p.relative_to(d).as_posix(): p.read_bytes() for p in (d / "src").rglob("*") if p.is_file()}
    for save in saves[:20]:
        old, new = read(save), read(after)
        changes = [("Added " if n not in old else "Deleted " if n not in new else "Changed ") + n[4:]
                   for n in sorted(old.keys() | new.keys()) if old.get(n) != new.get(n)]
        out.append({"id": save.name, "when": f"{save.name[6:8]}/{save.name[4:6]} {save.name[11:13]}:{save.name[13:15]}",
                    "changes": changes})
        after = save
    return out


def settings():
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def call(provider, key, path, body=None, base=None):
    headers = {"Content-Type": "application/json", "User-Agent": "BloxBridge"}
    if provider == "Claude":  # Claude has its own request format
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request((base or APIS[provider]) + path, json.dumps(body).encode() if body else None, headers)
    try:
        with urllib.request.urlopen(request, timeout=900) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", "replace")
        found = re.search(r'"message"\s*:\s*"([^"\\]{0,250})', raw)
        hint = {401: "The API key was rejected. Paste a new one and press Save key.", 402: "This needs paid credit.",
                404: "Check the model or the address.", 429: "Limit reached, or no credit for this model. "
                "Wait, pick a smaller model or switch provider."}.get(error.code, f"Error {error.code}.")
        raise ValueError(f"{provider}: {hint} {found[1] if found else raw[:200]}") from None
    except urllib.error.URLError:
        raise ValueError(f"Couldn't connect to {provider}. Check that it is running") from None


LOCAL = ("Ollama", "LM Studio")
CHATS = ROOT / "chats.json"


def chats():
    return json.loads(CHATS.read_text("utf-8")) if CHATS.exists() else {}


def shape(provider, message):
    """Put attached images in the form each provider expects."""
    urls = message.get("images")
    if not urls:
        return {"role": message["role"], "content": message["content"]}
    parts = [re.match(r"data:(image/[\w+.-]+);base64,(.+)", url, re.S).groups() for url in urls]
    if provider == "Ollama":
        return {"role": message["role"], "content": message["content"], "images": [data for _, data in parts]}
    if provider == "Claude":
        images = [{"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}} for kind, data in parts]
    else:
        images = [{"type": "image_url", "image_url": {"url": url}} for url in urls]
    return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}] + images}


def ask(provider, model, key, system, messages, effort):
    """Return (reply, thinking, cut off, effort ignored)."""
    length = len(system) + sum(len(m["content"]) for m in messages)  # text only, images don't count
    messages = [shape(provider, m) for m in messages]
    full = [{"role": "system", "content": system}] + messages
    level = effort if effort in ("low", "medium", "high") else None
    if provider == "Ollama":
        extras = [{"think": level}, {"think": True}] if level else [{"think": False}] if effort == "off" else []
    elif provider == "Claude":
        extras = [{"thinking": {"type": "adaptive"}, "output_config": {"effort": level}}] if level else \
            [{"thinking": {"type": "disabled"}}] if effort == "off" else []
    else:
        extras = [{"reasoning_effort": level or "none"}] if level or effort == "off" else []
    for extra in extras + [{}]:
        try:
            ignored = bool(extras) and not extra
            if provider == "Ollama":  # its own API, so context size and thinking can be set
                size = min(65536, max(16384, length // 3 + 8000))
                out = call(provider, key, "/api/chat", {"model": model, "messages": full, "stream": False,
                           "options": {"num_ctx": size}, **extra}, "http://localhost:11434")
                return out["message"]["content"], out["message"].get("thinking", ""), out.get("done_reason") == "length", ignored
            if provider == "Claude":
                out = call(provider, key, "/messages", {"model": model, "max_tokens": 16000, "system": system,
                           "messages": messages, **extra})
                return "".join(x.get("text", "") for x in out["content"] if x["type"] == "text"), "", out.get("stop_reason") == "max_tokens", ignored
            choice = call(provider, key, "/chat/completions", {"model": model, "messages": full, **extra})["choices"][0]
            message = choice["message"]
            return message["content"] or "", message.get("reasoning_content") or message.get("reasoning") or "", choice.get("finish_reason") == "length", ignored
        except ValueError as error:
            if not extra or not re.search("Error 400|think|reasoning|effort", str(error)):
                raise


class Api:
    def __init__(self):
        self._lock, self._log, self._server, self._errors = threading.RLock(), [], None, None
        self._model = None  # the FBX built this session, ready to upload
        self._pulled, self._pull_problem, self._max = time.time(), "", False

    def _say(self, text):
        self._log = (self._log + [f"{time.strftime('%H:%M')}  {text}"])[-60:]

    def _stop(self):
        if self._server and self._server.poll() is None:
            self._server.terminate()
            self._server.wait(5)

    def _running(self):
        return bool(self._server and self._server.poll() is None)

    def _serve(self):
        self._stop()
        with open(BACKUPS / "rojo.log", "w") as out:
            self._server = subprocess.Popen([str(BUNDLE / "rojo.exe"), "serve", project_file()], cwd=PROJECT, creationflags=QUIET,
                                            stdout=out, stderr=subprocess.STDOUT)
        time.sleep(2)
        if self._server.poll() is None:
            self._say("Server running on localhost:34872. Click Connect in Studio's Rojo plugin.")
        else:
            why = (BACKUPS / "rojo.log").read_text("utf-8", "replace").strip()[-400:]
            self._say(f"Server stopped. Press Start server.\n{why}")

    def _run(self):
        try:
            try:
                use(settings().get("folder") or DEFAULT)
            except Exception as error:
                self._say(f"Couldn't open your folder, using the default one: {error}")
                use(DEFAULT)
            subprocess.run([str(BUNDLE / "rojo.exe"), "plugin", "install"], capture_output=True, creationflags=QUIET, check=True)
            plugins = Path(os.environ["LOCALAPPDATA"]) / "Roblox" / "Plugins"
            plugins.mkdir(parents=True, exist_ok=True)
            shutil.copy(BUNDLE / "BloxBridgeErrors.lua", plugins)
            self._errors = errors.Errors()
            self._serve()
        except Exception as error:
            self._say(f"Setup problem: {error}")
        while True:
            try:
                found = core.find_zip(HOME / "Downloads", "bloxbridge")
                if found and core.ready(found):
                    with self._lock:
                        core.apply_zip(found, PROJECT, BACKUPS, check)
                    self._done(f"Updated from {found.name}")
                    self._auto_push("AI update")
            except Exception as error:
                self._say(f"Not applied: {error}")
            self._auto_pull()
            time.sleep(2)

    def _push(self, message):
        """Commit and push, asking first if that setting is on. Returns what happened."""
        folder = PROJECT
        if settings().get("ask_push", True) and not confirm("Push to GitHub?", f"{folder}\n\nCommit message: {message}"):
            return "Not pushed"
        with self._lock:
            if folder != PROJECT:
                return "Not pushed: the folder changed"
            gitsync.push(PROJECT, message, backup)
        self._say("Committed and pushed")
        return "Pushed"

    def _auto_push(self, message):
        """After an AI change. Runs on its own thread so the reply isn't held up."""
        if not (settings().get("auto_push") and gitsync.is_repo(PROJECT)):
            return

        def run():
            try:
                self._push(message[:72])
            except Exception as error:
                self._say(f"Auto push: {error}")

        threading.Thread(target=run, daemon=True).start()

    def _auto_pull(self):
        minutes = settings().get("auto") or 0
        if not minutes or time.time() - self._pulled < minutes * 60:
            return
        self._pulled = time.time()
        try:
            with self._lock:
                if gitsync.pull(PROJECT, backup):
                    self._done("Auto pull: got new changes")
            self._pull_problem = ""
        except Exception as error:
            if str(error) != self._pull_problem:  # say each problem once
                self._say(f"Auto pull: {error}")
                self._pull_problem = str(error)

    def _done(self, text):
        self._say(text)
        if self._errors:
            self._errors.clear()

    def state(self):
        saved = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
        return {"log": self._log[::-1], "rojo": self._running(), "asking": ASKING > 0, "folder": str(PROJECT), "files": project_files(),
                "file": project_file() if project_files() else "", "auto": saved.get("auto") or 0, "repo": gitsync.is_repo(PROJECT),
                "ask_apply": saved.get("ask_apply", False), "auto_push": saved.get("auto_push", False), "ask_push": saved.get("ask_push", True),
                "errors": self._errors.count() if self._errors else 0, "last": saved.get("last")}

    def _switch(self, folder):
        running, old = self._running(), PROJECT
        self._stop()
        try:
            use(folder)
            remember(folder=str(PROJECT), projfile="", auto=0, auto_push=False)
        except Exception:
            use(old)
            raise
        finally:
            if running:
                self._serve()
        if self._errors:
            self._errors.clear()
        self._say(f"Using {PROJECT}")

    def _sync(self, action, a, b):
        if action == "choose":
            kind = getattr(webview, "FileDialog", None)
            picked = webview.windows[0].create_file_dialog(kind.FOLDER if kind else webview.FOLDER_DIALOG)
            if not picked:
                return "No folder chosen"
        with self._lock:
            if action == "choose":
                self._switch(picked[0])
                return "Folder changed"
            if action == "clone":
                self._switch(gitsync.clone(a, HOME / "Documents" / "BloxBridge-repos"))
                return "Cloned and opened"
            if action == "link":
                gitsync.link(PROJECT, a)
                return "Linked. Press Commit & push"
            if action == "file":
                if a not in project_files():
                    raise ValueError("That project file is missing")
                remember(projfile=a)
                if self._running():
                    self._serve()
                return f"Rojo now uses {a}"
            if action == "pull":
                if not gitsync.pull(PROJECT, backup):
                    return "Already up to date"
                self._done("Pulled new changes")
                return "Pulled"
            if action == "auto":
                remember(auto=int(a))
                self._pulled, self._pull_problem = time.time(), ""
                return "Auto pull on" if int(a) else "Auto pull off"
            gitsync.identity(PROJECT, a, b)
            return "Saved"

    def _window(self, what, width, height):
        window = webview.windows[0]
        if what == "close":
            window.destroy()
        elif what == "min":
            window.minimize()
        elif what == "max":
            if self._max:
                window.restore()
            else:
                try:  # a borderless window would otherwise cover the taskbar
                    from System.Windows.Forms import Screen
                    window.native.MaximizedBounds = Screen.FromControl(window.native).WorkingArea
                except Exception:
                    pass
                window.maximize()
            self._max = not self._max
        elif what == "size" and not self._max:
            window.resize(max(720, int(width)), max(520, int(height)))

    def _models(self, action, a, b, c):
        if action == "model_info":
            saved = settings()
            return {"user": saved.get("roblox_user", ""), "key": bool(saved.get("roblox_key"))}
        if action == "model_setup":  # a=API key (blank keeps the old one), b=user ID
            key, user = re.sub(r"[\s\"']", "", a), b.strip()
            if not user.isdigit() or not (key or settings().get("roblox_key")):
                raise ValueError("Enter your API key and your user ID (numbers only)")
            remember(roblox_user=user, **({"roblox_key": key} if key else {}))
            return {"message": "Saved"}
        if action == "model_blender":
            kind = getattr(webview, "FileDialog", None)
            picked = webview.windows[0].create_file_dialog(kind.OPEN if kind else webview.OPEN_DIALOG,
                                                           file_types=("Blender program (blender.exe)",))
            if not picked:
                return {"message": "Nothing chosen"}
            if Path(picked[0]).stem.lower() != "blender":
                raise ValueError("Choose blender.exe")
            remember(blender=picked[0])
            return {"message": "Blender set"}
        if action == "model_write":  # a=provider, b=model, c=JSON {text, script, error}
            req, saved = json.loads(c), settings()
            APIS["Other"] = saved.get("url", "")
            key = saved.get(a) or ("local" if a in LOCAL else "")
            if not key or not b:
                raise ValueError("Pick your AI and model under the chat box first")
            text = req["text"].strip()
            if not text:
                raise ValueError("Describe the model first")
            if req["error"]:
                text += f"\n\nThis script failed:\n```python\n{req['script']}\n```\nError: {req['error']}\nSend the whole fixed script."
            reply, _, cut, _ = ask(a, b, key, blender.PROMPT + skills.use(req["text"])[0], [{"role": "user", "content": text}], "auto")
            if cut:
                raise ValueError("the reply was cut off. Ask for a simpler model")
            return {"script": blender.extract(re.sub(r"<think>.*?</think>", "", reply, flags=re.S)), "message": "Read the script, then run it"}
        if action == "model_run":  # a=script, b=name
            blender.check(a)
            program = blender.find(settings().get("blender", ""))
            if not confirm("Run this script in Blender?", "It runs on your PC. Only continue if you have looked at it."):
                return {"message": "Not run"}
            self._model = None
            fbx, png, info = blender.build(program, BUNDLE / "blender_runner.py", a, b, QUIET)
            self._model = (fbx, b)
            self._say(f"Model built: {fbx.name}")
            return {"message": f"Built: {info['parts']} parts, {info['triangles']:,} triangles. Saved as {fbx.name}",
                    "preview": "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode() if png else ""}
        if action == "model_add":  # into the game without uploading
            if not self._model:
                raise ValueError("Build a model first")
            with self._lock:
                backup()
                key = ingame.add(PROJECT, self._model[0].with_suffix(".json"), self._model[1])
                self._done(f"Applied model {key}")
                self._auto_push(f"Add model {key}")
            return {"message": f"Added {key} to your game. Press Play in Studio to see it"}
        if action == "model_upload":
            if not self._model:
                raise ValueError("Build a model first")
            saved = settings()
            if not confirm("Upload to Roblox?", f"{self._model[1]}\n\nIt goes to your account and through Roblox moderation."):
                return {"message": "Not uploaded"}
            asset = blender.upload(saved.get("roblox_key"), saved.get("roblox_user"), *self._model)
            self._say(f"Uploaded to Roblox, asset ID {asset}")
            return {"asset": asset, "message": f"Uploaded. Asset ID {asset}"}
        raise ValueError("unknown action")

    def do(self, action, a="", b="", c=""):
        try:
            if action == "window":
                self._window(a, b, c)
                return {}
            if action.startswith("model_"):
                return self._models(action, a, b, c)
            if action == "skills":
                return {"skills": skills.every()}
            if action == "skill_save":  # a=JSON
                s = json.loads(a)
                with self._lock:
                    key = skills.save(s["id"], s["name"], s["group"], s["description"], s["body"])
                return {"id": key, "message": "Skill saved"}
            if action == "skill_on":  # a=id, b="1" or ""
                skills.switch(a, bool(b))
                return {"message": "Saved"}
            if action == "skill_delete":
                if not confirm("Delete this skill?", a):
                    return {"message": "Kept"}
                skills.delete(a)
                return {"deleted": True, "message": "Skill deleted"}
            if action == "skill_import":
                kind = getattr(webview, "FileDialog", None)
                picked = webview.windows[0].create_file_dialog(kind.OPEN if kind else webview.OPEN_DIALOG, allow_multiple=True,
                                                               file_types=("Skill files (*.md;*.txt;*.zip;*.skill)",))
                return {"message": skills.bring_in(picked) if picked else "Nothing chosen"}
            if action == "skill_folder":
                skills.FOLDER.mkdir(parents=True, exist_ok=True)
                os.startfile(skills.FOLDER)
                return {"message": "Opened the skills folder"}
            if action == "prompt" or action == "project" or action == "errors":
                text = PROMPT + skills.use("")[0] if action == "prompt" else pack() if action == "project" else (self._errors.report() if self._errors else "")
                if not text:
                    return {"message": "Nothing to copy yet"}
                subprocess.run("clip", input=text.encode("utf-16"), creationflags=QUIET, check=True)
                return {"message": "Copied"}
            if action == "history":
                return {"history": history()}
            if action == "notes":
                return {"text": files().get("NOTES.md", "")}
            if action == "models":  # a=provider, b=key, c=address for Other
                saved = settings()
                key = re.sub(r"[\s\"']", "", b).removeprefix("Bearer")
                if a == "Other":
                    url = c.strip().rstrip("/").removesuffix("/chat/completions") or saved.get("url", "")
                    if not re.match(r"https://|http://(localhost|127\.0\.0\.1)[:/]", url):
                        raise ValueError("Enter the API address, starting with https://")
                    if url != saved.get("url"):
                        saved.pop("Other", None)  # never send an old key to a new address
                    saved["url"] = APIS["Other"] = url
                    key = key or saved.get(a) or "none"
                key = key or saved.get(a) or ("local" if a in LOCAL else "")
                if not key:
                    raise ValueError(f"Add your {a} key on the Models page")
                if a == "OpenRouter":
                    call(a, key, "/key")  # the model list is public, so it doesn't test the key
                ids = [m["id"].removeprefix("models/") for m in call(a, key, "/models")["data"]]
                saved[a] = key
                CONFIG.write_text(json.dumps(saved))
                ids = [i for i in ids if not re.search("embed|whisper|tts|audio|image|dall-e|moderation|realtime|transcri|sora|veo|imagen", i)]
                if a == "OpenRouter":
                    ids = ["openrouter/free"] + [i for i in ids if i.endswith(":free")]
                if a == "Gemini":  # strongest free models first, then the newest Flash
                    ids.sort(key=lambda i: (i == "gemini-helium", i == "gemini-4-hydrogen", "flash" in i, "lite" not in i, [int(n) for n in re.findall(r"\d+", i)[:2]]), reverse=True)
                return {"models": ids}
            if action == "chats":
                return {"chats": [{"id": k, "title": v["title"]} for k, v in reversed(chats().items())]}
            if action == "open":
                return {"messages": tidied(chats()[a]["messages"])}
            if action == "delete":
                all_chats = chats()
                all_chats.pop(a, None)
                CHATS.write_text(json.dumps(all_chats), "utf-8")
                return {"message": "Chat deleted"}
            if action == "claudecode":  # the official app with the user's own sign-in; we only open it
                if not shutil.which("claude"):
                    raise ValueError("Claude Code isn't installed. Install it from claude.com/claude-code, then try again")
                notes = PROJECT / "CLAUDE.md"
                if not notes.exists():
                    notes.write_text("Roblox game synced to Studio by Rojo. Edit files here.\n" + RULES, "utf-8")
                backup()
                subprocess.Popen(["cmd", "/k", "claude"], cwd=PROJECT, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
                return {"message": "Claude Code opened in your project"}
            if action == "chat":  # a=provider, b=model, c=JSON {id, text, effort, errors}
                req, saved = json.loads(c), settings()
                APIS["Other"] = saved.get("url", "")
                key = saved.get(a) or ("local" if a in LOCAL else "")
                if not key:
                    raise ValueError(f"Add your {a} key on the Models page")
                cid = req["id"] or core.stamp()
                chat = chats().get(cid) or {"title": req["text"][:40], "messages": [], "summary": "", "start": 0}
                text = req["text"]
                if req["errors"] and self._errors and self._errors.count():
                    text += "\n\n" + self._errors.report()
                recent = chat["messages"][chat["start"]:]
                if len(recent) > 2 and len(json.dumps(recent)) > (20000 if a in LOCAL else 40000):  # auto handover
                    old = json.dumps([[m["role"], m["content"]] for m in recent[:-2]])
                    chat["summary"] = ask(a, b, key, "Write a handover note under 300 words: the game, what was built, "
                        "decisions, open problems and next step.", [{"role": "user", "content": chat["summary"] + old}], "off")[0]
                    chat["start"] = len(chat["messages"]) - 2
                    recent = recent[-2:]
                system = f"You are a friendly Roblox Studio helper. Answer questions and chat in plain words, with no code. "\
                    f"Write files only when the user asks you to build, change or fix something, and then say in a line or two what you did.\n{RULES}\n{BLOCKS}\nHandover from earlier:\n{chat['summary']}\nRojo project file:\n{(PROJECT / project_file()).read_text('utf-8', 'replace')}\nCurrent files:\n{pack()}"
                extra, used = skills.use(req["text"])
                if (PROJECT / "src" / "shared" / "Models").is_dir():
                    system += "\n" + ingame.NOTE
                system += extra
                sent = [{"role": m["role"], "content": m["content"] + (f"\n[App: {m['note']}]" if m.get("note") else "")} for m in recent]
                reply, thinking, cut, ignored = ask(a, b, key, system, sent + [{"role": "user", "content": text, "images": req.get("images")}], req["effort"])
                reply = tidy(re.sub(r"<think>.*?</think>", "", reply, flags=re.S).strip())
                if cut or not reply:
                    raise ValueError("the reply was cut off or empty. Ask for a smaller change or try another model")
                note = ""
                if "```" in reply or re.search(r"^DELETE ", reply, re.M):
                    try:
                        with self._lock:
                            note = apply_reply(reply)
                            self._done(note)
                        self._auto_push(note)
                    except Exception as error:
                        note = f"Not applied: {error}"
                if ignored:
                    note += " (this model ignored the thinking setting)"
                if used:
                    note = f"{note} · Skills: {', '.join(used)}" if note else f"Skills: {', '.join(used)}"
                chat["messages"] += [{"role": "user", "content": text}, {"role": "assistant", "content": reply, "thinking": thinking, "note": note}]
                all_chats = chats()
                all_chats[cid] = chat
                CHATS.write_text(json.dumps(all_chats), "utf-8")
                remember(last=[a, b])
                return {"id": cid, "messages": tidied(chat["messages"])}
            if action == "server":  # a = start or stop
                if a == "stop":
                    self._stop()
                    self._say("Server stopped")
                    return {"message": "Server stopped"}
                subprocess.run(["taskkill", "/F", "/IM", "rojo.exe"], capture_output=True, creationflags=QUIET)
                time.sleep(1)
                self._serve()
                return {"message": "Server started" if self._running() else "Server did not start. See Project"}
            if action == "push":  # a=commit message
                return {"message": self._push(a.strip() or "Update from BloxBridge")}
            if action == "set":  # a=setting, b="1" or ""
                if a not in ("ask_apply", "auto_push", "ask_push"):
                    raise ValueError("unknown setting")
                remember(**{a: bool(b)})
                return {"message": "Saved"}
            if action in ("choose", "clone", "link", "file", "pull", "auto", "identity"):
                return {"message": self._sync(action, a, b)}
            with self._lock:
                if action == "paste":
                    done = apply_reply(a)
                    self._done(done)
                    self._auto_push(done)
                elif action == "save":
                    (PROJECT / "NOTES.md").write_text(a, "utf-8")
                elif action == "undo":
                    self._done("Restored the previous version" if core.undo(PROJECT, BACKUPS) else "Nothing to undo")
                elif action == "restore":
                    if not re.fullmatch(r"v-[\d-]+", a):
                        raise ValueError("unknown version")
                    backup()
                    core.restore(BACKUPS / a, PROJECT)
                    self._done("Restored an older version")
                elif action == "new":
                    core.new_game(PROJECT, BACKUPS)
                    self._done("Started a new game. History keeps the old one")
            return {"message": "Done"}
        except Exception as error:
            self._say(f"Problem: {error}")
            return {"message": f"Problem: {error}"}


if __name__ == "__main__":
    api = Api()
    webview.create_window("BloxBridge", html=(BUNDLE / "ui.html").read_text("utf-8").replace("/*MASCOT*/", (BUNDLE / "mascot.css").read_text()), js_api=api, width=940, height=660, min_size=(720, 520),
                          frameless=True, easy_drag=False, background_color="#06050b")
    webview.start(lambda: threading.Thread(target=api._run, daemon=True).start())
    if api._server:
        api._server.terminate()
