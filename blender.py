"""3D models: the AI writes a Blender script, Blender runs it, Roblox Open Cloud takes the upload."""
import ast, json, re, shutil, subprocess, time, urllib.error, urllib.request, uuid
from pathlib import Path

FOLDER = Path.home() / "Documents" / "BloxBridge-models"
PROMPT = """Write one Blender Python script that builds the model the user describes, for use in a Roblox game.
Reply with the script in a single ```python code block and one short line about it.
Only import bpy, bmesh, math, mathutils or random. The scene starts empty.
Do not add cameras or lights, and do not read, save, export or render anything: the app does that.
Sizes are in Roblox studs: 1 unit is 1 stud, and a player is about 5 units tall.
Keep it low poly (under 4,000 triangles in total unless asked for more), use closed meshes, stand it on Z=0 and face -Y.
Give each part a clear name and a Principled BSDF material with a base colour."""
MODULES = {"bpy", "bmesh", "math", "mathutils", "random"}
NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "getattr", "setattr", "delattr",
         "input", "breakpoint", "__builtins__"}
PARTS = {"wm", "app", "utils", "libraries", "images", "texts", "text", "script", "preferences", "filepath", "save",
         "save_render", "export_scene", "export_mesh", "import_scene", "import_mesh", "render", "sys", "os", "driver_add", "handlers"}


def check(code):
    """Stop scripts that reach for files or programs. A safety net, not a sandbox: the user still reads the script."""
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        raise ValueError(f"the script has a code error on line {error.lineno}: {error.msg}") from None
    for node in ast.walk(tree):
        bad = None
        if isinstance(node, ast.Import):
            bad = next((a.name for a in node.names if a.name not in MODULES), None)
        elif isinstance(node, ast.ImportFrom):
            bad = node.module if node.module not in MODULES else next((a.name for a in node.names if a.name in PARTS or a.name == "*"), None)
        elif isinstance(node, ast.Name) and node.id in NAMES:
            bad = node.id
        elif isinstance(node, ast.Attribute) and (node.attr in PARTS or node.attr.startswith("__")):
            bad = node.attr
        if bad:
            raise ValueError(f"blocked: the script uses '{bad}' on line {node.lineno}, which a model doesn't need")


def extract(reply):
    found = re.search(r"```[\w+-]*[ \t]*\n(.*?)```", reply, re.S)
    code = (found[1] if found else reply).strip()
    if "bpy" not in code:
        raise ValueError("the AI didn't send a Blender script. Try again or pick another model")
    return code


def find(chosen=""):
    """The Blender program: the one the user chose, else the newest installed."""
    if chosen and Path(chosen).is_file():
        return chosen
    installed = sorted(Path("C:/Program Files/Blender Foundation").glob("*/blender.exe"),
                       key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.name)])
    found = str(installed[-1]) if installed else shutil.which("blender")
    if not found:
        raise ValueError("Blender wasn't found. Install it from blender.org, or press Choose Blender")
    return found


def build(program, runner, code, name, flags=0):
    """Run the script. Returns (fbx path, preview path or None, what was built)."""
    check(code)
    FOLDER.mkdir(parents=True, exist_ok=True)
    stem = (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "model") + time.strftime("-%m%d-%H%M%S")
    script, fbx, png = (FOLDER / f"{stem}{end}" for end in (".py", ".fbx", ".png"))
    script.write_text(code, "utf-8")
    try:
        run = subprocess.run([program, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                              "--python", str(runner), "--", str(script), str(fbx), str(png)],
                             capture_output=True, text=True, errors="replace", timeout=300, creationflags=flags)
    except subprocess.TimeoutExpired:
        raise ValueError("Blender took over 5 minutes. Ask for a simpler model") from None
    out = run.stdout + run.stderr
    done = re.search(r"^BLOXRESULT (.*)$", out, re.M)
    if run.returncode or not done or not fbx.is_file():
        why = re.search(r"BLOXERROR (.*)", out)
        raise ValueError(why[1] if why else "Blender couldn't build it:\n" + out.strip()[-600:])
    return fbx, png if png.is_file() else None, json.loads(done[1])


def _send(request):
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        hint = {401: "The Roblox API key was rejected.", 403: "The key needs Assets read and write, and your user ID must match it.",
                429: "Roblox upload limit reached. Try later."}.get(error.code, f"Roblox error {error.code}.")
        raise ValueError(f"{hint} {error.read().decode('utf-8', 'replace')[:200]}") from None
    except urllib.error.URLError:
        raise ValueError("Couldn't reach Roblox. Check your internet") from None


def upload(key, user, fbx, name, base="https://apis.roblox.com/assets/v1"):
    """Upload an FBX as a Model. Returns its asset ID."""
    if not key or not re.fullmatch(r"\d+", user or ""):
        raise ValueError("Add your Roblox API key and user ID first")
    if fbx.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("Roblox accepts files up to 20 MB. Ask for a simpler model")
    info = {"assetType": "Model", "displayName": name[:50] or "BloxBridge model", "description": "Made with BloxBridge",
            "creationContext": {"creator": {"userId": user}}}
    mark = uuid.uuid4().hex
    body = (f'--{mark}\r\nContent-Disposition: form-data; name="request"\r\n\r\n{json.dumps(info)}\r\n'
            f'--{mark}\r\nContent-Disposition: form-data; name="fileContent"; filename="model.fbx"\r\n'
            f'Content-Type: model/fbx\r\n\r\n').encode() + fbx.read_bytes() + f"\r\n--{mark}--\r\n".encode()
    result = _send(urllib.request.Request(base + "/assets", body, {"x-api-key": key,
                   "Content-Type": f"multipart/form-data; boundary={mark}"}))
    operation = result.get("path", "").split("/")[-1]
    for _ in range(45):
        if result.get("done"):
            break
        time.sleep(2)
        result = _send(urllib.request.Request(f"{base}/operations/{operation}", headers={"x-api-key": key}))
    if not result.get("done"):
        raise ValueError("Roblox is still processing it. Look in your inventory in a few minutes")
    asset = result.get("response", {}).get("assetId")
    if not asset:
        raise ValueError(f"Roblox refused the upload: {result.get('error', {}).get('message', 'no reason given')}")
    return asset
