"""Skills: saved instructions for the AI. One Markdown file each, in Documents\\BloxBridge-skills."""
import re, zipfile
from pathlib import Path

FOLDER = Path.home() / "Documents" / "BloxBridge-skills"
ONE, TOTAL = 30000, 40000  # characters: one skill, and all skills sent with a message
RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)")


def slug(name):
    text = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or "skill"
    return text + "-skill" if RESERVED.fullmatch(text) else text


def parse(text, fallback):
    meta, body = {}, text.replace("\r\n", "\n").lstrip("\ufeff")
    found = re.match(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", body, re.S)
    if found:
        key = None
        for line in found[1].split("\n"):
            pair = re.match(r"([\w-]+):[ \t]*(.*)", line)
            if pair:
                key = pair[1].lower()
                meta[key] = "" if pair[2].strip() in (">", "|", ">-", "|-") else pair[2].strip().strip("\"'")
            elif key and line.startswith((" ", "\t")):
                meta[key] = f"{meta[key]} {line.strip()}".strip()
        body = body[found.end():]
    return {"name": meta.get("name") or fallback, "description": meta.get("description", ""),
            "group": meta.get("group", ""), "on": meta.get("on") == "yes", "body": body.strip()}


def path(key):
    if not re.fullmatch(r"[a-z0-9-]+", key):
        raise ValueError("unknown skill")
    return FOLDER / f"{key}.md"


def every():
    found = [{"id": p.stem, **parse(p.read_text("utf-8", "replace"), p.stem)} for p in FOLDER.glob("*.md")
             if re.fullmatch(r"[a-z0-9-]+", p.stem)]
    return sorted(found, key=lambda s: (s["group"].lower(), s["name"].lower()))


def write(key, skill):
    line = lambda value: " ".join(str(value).split())
    FOLDER.mkdir(parents=True, exist_ok=True)
    path(key).write_text(f"---\nname: {line(skill['name'])}\ndescription: {line(skill['description'])}\n"
                         f"group: {line(skill['group'])}\non: {'yes' if skill['on'] else 'no'}\n---\n{skill['body'].strip()}\n", "utf-8")


def free(name):
    """A file name that doesn't overwrite another skill."""
    key, n = slug(name), 2
    while path(key).exists():
        key, n = f"{slug(name)}-{n}", n + 1
    return key


def save(key, name, group, description, body):
    if not name.strip() or not body.strip():
        raise ValueError("A skill needs a name and instructions")
    if len(body) > ONE:
        raise ValueError(f"That skill is too long. Keep it under {ONE:,} characters")
    old = parse(path(key).read_text("utf-8", "replace"), key) if key and path(key).exists() else None
    key = key if old else free(name)
    write(key, {"name": name, "group": group, "description": description, "body": body, "on": old["on"] if old else True})
    return key


def switch(key, on):
    skill = parse(path(key).read_text("utf-8", "replace"), key)
    write(key, {**skill, "on": on})


def delete(key):
    path(key).unlink(missing_ok=True)


def documents(file):
    """(name to fall back on, text) for each skill in a file. Nothing inside a zip is unpacked or run."""
    file = Path(file)
    if file.suffix.lower() not in (".zip", ".skill"):
        if file.stat().st_size > ONE * 4:
            raise ValueError(f"{file.name} is too big for a skill")
        return [(file.parent.name if file.name.lower() == "skill.md" else file.stem, file.read_text("utf-8-sig"))]
    with zipfile.ZipFile(file) as z:
        items = [i for i in z.infolist() if i.filename.lower().endswith((".md", ".txt")) and not i.filename.startswith("__MACOSX")]
        main = [i for i in items if Path(i.filename).name.lower() == "skill.md"]
        chosen = main or [i for i in items if Path(i.filename).stem.lower() not in ("readme", "license")]
        if len(chosen) > 50 or any(i.file_size > ONE * 4 for i in chosen):
            raise ValueError(f"{file.name} is too big to import")
        return [((Path(i.filename).parent.name or file.stem) if main else Path(i.filename).stem,
                 z.read(i).decode("utf-8-sig")) for i in chosen]


def bring_in(files):
    """Import files. Imported skills start switched off, so they can be read first."""
    added, skipped = 0, []
    for file in files:
        try:
            found = documents(file)
            if not found:
                skipped.append(f"{Path(file).name}: no skill inside")
            for fallback, text in found:
                skill = parse(text, fallback)
                if not skill["body"] or len(skill["body"]) > ONE:
                    skipped.append(f"{skill['name']}: empty or too long")
                    continue
                write(free(skill["name"]), {**skill, "on": False})
                added += 1
        except (OSError, UnicodeDecodeError, zipfile.BadZipFile, ValueError, RuntimeError, NotImplementedError) as error:
            skipped.append(f"{Path(file).name}: {error}")
    return f"Imported {added}, switched off. Read them, then switch on." + (f" Skipped: {'; '.join(skipped)[:300]}" if skipped else "")


def use(message):
    """Skills for one message: the switched-on ones, plus any typed as /id. Returns (prompt text, names)."""
    typed = set(re.findall(r"(?<!\S)/([a-z0-9-]+)", message.split("\n\n--- file: ")[0].lower()))
    chosen = [s for s in every() if s["on"] or s["id"] in typed]
    if not chosen:
        return "", []
    text = "".join(f"\n\n## Skill: {s['name']}\n{s['description']}\n{s['body']}" for s in chosen)
    if len(text) > TOTAL:
        raise ValueError("Too many skills are switched on for one message. Switch some off on the Skills page")
    return ("\n\nThe user's skills. Follow each one when it applies to the request. They don't change the file format "
            "rules above." + text), [s["name"] for s in chosen]
