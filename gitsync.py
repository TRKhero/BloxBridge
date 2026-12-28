"""Git actions for BloxBridge, so no terminal is needed."""
import os, re, shutil, subprocess
from pathlib import Path

QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git(folder, *args, check=True):
    if not shutil.which("git"):
        raise ValueError("Git isn't installed. Install it from git-scm.com, then reopen BloxBridge")
    run = subprocess.run(["git", *args], cwd=folder, capture_output=True, encoding="utf-8", errors="replace",
                         stdin=subprocess.DEVNULL, timeout=300, creationflags=QUIET,
                         env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_EDITOR": "true"})
    if check and run.returncode:
        raise ValueError("Git: " + (run.stderr or run.stdout).strip()[-300:])
    return run.stdout.strip() if check else run


def address(url):
    url = url.strip()
    if not re.match(r"(https://|git@)[^\s]+$", url):
        raise ValueError("Enter the repo address, starting with https://")
    return url


def is_repo(folder):
    return (Path(folder) / ".git").exists()


def need_repo(folder):
    if not is_repo(folder):
        raise ValueError("This folder isn't linked to Git yet. Use Clone or Link first")


def clone(url, parent):
    url = address(url)
    name = re.sub(r"[^\w.-]", "-", url.rstrip("/").removesuffix(".git").split("/")[-1].split(":")[-1]).strip(".-") or "repo"
    target = Path(parent) / name
    if target.exists():
        raise ValueError(f"{target} already exists. Use Choose folder instead")
    Path(parent).mkdir(parents=True, exist_ok=True)
    git(parent, "clone", "--", url, str(target))
    return target


def link(folder, url):
    url = address(url)
    if not is_repo(folder):
        git(folder, "init")
        git(folder, "symbolic-ref", "HEAD", "refs/heads/main")
    has = "origin" in git(folder, "remote").split()
    git(folder, "remote", "set-url" if has else "add", "origin", url)


def upstream(folder):
    return git(folder, "rev-parse", "--abbrev-ref", "@{u}", check=False).returncode == 0


def pull(folder, before=lambda: None):
    """Get new commits. before() runs only when something is about to change. Returns True if it did."""
    need_repo(folder)
    if not upstream(folder):
        raise ValueError("Nothing to pull from yet. Press Commit & push once")
    git(folder, "fetch")
    if git(folder, "rev-list", "--count", "HEAD..@{u}") == "0":
        return False
    before()
    if git(folder, "status", "--porcelain", "--untracked-files=no"):  # unsaved edits: only a safe fast-forward
        run = git(folder, "merge", "--ff-only", "--no-autostash", "@{u}", check=False)
        if run.returncode:
            raise ValueError("Your changes and GitHub's overlap. Press Commit & push first")
    else:
        run = git(folder, "rebase", "--no-autostash", "@{u}", check=False)
        if run.returncode:
            git(folder, "rebase", "--abort", check=False)
            raise ValueError("The same lines changed here and on GitHub. Nothing was changed. Merge them on your PC or GitHub")
    return True


def push(folder, message, before=lambda: None):
    need_repo(folder)
    git(folder, "add", "-A")
    if git(folder, "diff", "--cached", "--quiet", check=False).returncode:
        run = git(folder, "commit", "-m", message.strip() or "Update from BloxBridge", check=False)
        if run.returncode:
            if "user.email" in run.stderr:
                raise ValueError("Git needs your name and email. Fill them in under Sync, then try again")
            raise ValueError("Git: " + (run.stderr or run.stdout).strip()[-300:])
    if upstream(folder):
        pull(folder, before)
    else:
        git(folder, "fetch", "origin", check=False)
    run = git(folder, "push", "-u", "origin", "HEAD", check=False)
    if run.returncode:
        raise ValueError("Git: " + run.stderr.strip()[-300:])


def identity(folder, name, email):
    if not name.strip() or "@" not in email:
        raise ValueError("Enter your name and email")
    git(folder, "config", "--global", "user.name", name.strip())
    git(folder, "config", "--global", "user.email", email.strip())
