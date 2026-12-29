"""File handling for BloxBridge: apply downloaded zips, back up and undo."""
import json, re, shutil, tempfile, time, zipfile
from datetime import datetime
from pathlib import Path


TREE = {"name": "BloxBridge", "tree": {
    "$className": "DataModel",
    "ReplicatedStorage": {"BloxBridge": {"$path": "src/shared"}},
    "ServerScriptService": {"BloxBridge": {"$path": "src/server"}},
    "StarterPlayer": {"StarterPlayerScripts": {"BloxBridge": {"$path": "src/client"}}},
}}


def snapshot(project, dest):
    """Back up scripts, notes and project files. Never .git or anything else in a repo."""
    project, dest = Path(project), Path(dest)
    dest.mkdir(parents=True)
    if (project / "src").is_dir():
        shutil.copytree(project / "src", dest / "src")
    for file in [project / "NOTES.md", *project.glob("*.project.json")]:
        if file.is_file():
            shutil.copy2(file, dest)


def restore(save, project):
    """Put scripts and notes back. The project folder itself stays, because Rojo runs inside it."""
    save, project = Path(save), Path(project)
    if (project / "src").exists():
        shutil.rmtree(project / "src")
    if (save / "src").is_dir():
        shutil.copytree(save / "src", project / "src")
    if (save / "NOTES.md").is_file():
        shutil.copy2(save / "NOTES.md", project)


def setup(project):
    """Create whatever Rojo needs that is missing."""
    project = Path(project)
    for part in ("shared", "server", "client"):
        (project / "src" / part).mkdir(parents=True, exist_ok=True)
    if not any(project.glob("*.project.json")):  # never overwrite your own Rojo setup
        (project / "default.project.json").write_text(json.dumps(TREE, indent=2))


def new_game(project, backups):
    """Back up the current scripts, then start empty."""
    project, backups = Path(project), Path(backups)
    backups.mkdir(parents=True, exist_ok=True)
    snapshot(project, backups / f"v-{stamp()}")
    shutil.rmtree(project / "src", ignore_errors=False)
    if (project / "LOG.md").is_file():  # the old game's history
        shutil.move(str(project / "LOG.md"), backups / f"log-{stamp()}.md")
    setup(project)


def find_zip(downloads, name):
    """Oldest waiting download called name.zip or 'name (1).zip'."""
    pattern = re.compile(rf"^{re.escape(name)}( \(\d+\))?\.zip$", re.IGNORECASE)
    found = [p for p in Path(downloads).glob("*.zip") if pattern.match(p.name)]
    return min(found, key=lambda p: p.stat().st_mtime, default=None)


def stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def ready(path):
    """False while a browser may still be writing the download."""
    info = Path(path).stat()
    if info.st_size == 0:
        return False
    return zipfile.is_zipfile(path) or time.time() - info.st_mtime > 60


def deletions(root, project):
    """Paths listed in delete.txt. Only things inside src/ are allowed."""
    listing = root / "delete.txt"
    if not listing.exists():
        return []
    source, targets = (project / "src").resolve(), []
    for line in listing.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            target = (project / line.strip().replace("\\", "/")).resolve()
            if source not in target.parents:
                raise ValueError(f"delete.txt may only list files inside src/: {line.strip()}")
            targets.append(target)
    return targets


def apply_zip(zip_path, project, backups, check=None):
    """Merge a full or changed-files-only zip into project, keeping a backup. Returns what changed."""
    project, backups = Path(project).resolve(), Path(backups)
    backups.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory() as temp:
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(temp)  # zipfile strips ".." and drive letters
            root = Path(temp) / "bloxbridge"
            if not root.is_dir():
                root = Path(temp)
                inside = list(root.iterdir())
                if not (root / "src").is_dir() and len(inside) == 1 and inside[0].is_dir() and inside[0].name != "src":
                    root = inside[0]  # the zip wraps everything in a folder with another name
            if not ((root / "src").is_dir() or (root / "delete.txt").is_file() or (root / "NOTES.md").is_file()):
                raise ValueError("the zip needs a bloxbridge folder with src/ inside")
            targets = deletions(root, project)
            changed = [p.relative_to(root).as_posix() for p in sorted(root.rglob("*"))
                       if p.is_file() and (p.relative_to(root).parts[0] == "src" or p.name == "NOTES.md")]
            changed += [f"deleted {t.relative_to(project).as_posix()}" for t in targets]
            if check:
                check(root)
            if project.exists():
                snapshot(project, backups / f"v-{stamp()}")
            for target in targets:
                if target.is_dir():
                    shutil.rmtree(target)
                elif target.exists():
                    target.unlink()
            shutil.copytree(root, project, dirs_exist_ok=True, ignore=shutil.ignore_patterns("delete.txt", "*.project.json", ".git"))
            setup(project)
    except Exception:
        shutil.move(str(zip_path), backups / f"bad-{stamp()}.zip")
        raise
    shutil.move(str(zip_path), backups / f"applied-{stamp()}.zip")
    return changed


def undo(project, backups):
    """Restore the newest backup. Returns False if there is none."""
    project, backups = Path(project), Path(backups)
    versions = sorted(backups.glob("v-*"))
    if not versions:
        return False
    snapshot(project, backups / f"undone-{stamp()}")
    restore(versions[-1], project)
    versions[-1].rename(backups / f"used-{stamp()}")
    return True
