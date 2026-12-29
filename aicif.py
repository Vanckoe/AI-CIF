"""Install, check or remove the portable AICIF skills in one project (Python 3.9+)."""

import argparse
import json
import os
from pathlib import Path
import tempfile


BASE = Path(__file__).resolve().parent
STATE = ".aicif/install.json"
FORMAT = 2
TARGETS = {"codex": (".agents", "AGENTS.md"), "claude": (".claude", "CLAUDE.md")}
FLOWS = ("map", "work", "review", "improve", "release")
REFERENCES = (
    "core.md",
    "verification.md",
    "continuous-improvement.md",
    "templates/local.md",
    "templates/events.md",
    "templates/experiment.md",
    "templates/evidence.md",
)
SCRIPTS = ("check_evidence.py", "report.py")
MARK = b"<!-- AICIF:"
BLOCK = """<!-- AICIF:begin v2 -->
### AICIF
For substantive work in this project, use this root's .aicif/core.md and
the relevant .aicif/flows/ file (map, work, review, improve, release).
Respect project instructions, scope and permissions. Check local paths
before reading. Skip symlinks and never borrow another project's context.
Verify trivial edits directly. Report actual checks and residual risk.
<!-- AICIF:end v2 -->"""
SCOPE = """Проверь, что этот навык установлен в целевом проекте. Ссылки на
методику отсчитывай от каталога этого файла. До чтения убедись, что
.aicif и нужные файлы находятся в том же корне без символических ссылок.
При несовпадении остановись. Не ищи материалы в другом проекте."""


def file_path(root, relative):
    """Check path components without following a link into another workspace."""
    path = root
    for part in Path(relative).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Symbolic link: {relative}")
    if path.exists():
        if not path.is_file():
            raise ValueError(f"Expected file: {relative}")
        if path.stat().st_nlink > 1:
            raise ValueError(f"Shared file (hard link): {relative}")
    return path


def read(root, relative):
    path = file_path(root, relative)
    return path.read_bytes() if path.exists() else None


def payload(agents):
    """Copy only published resources. Extra files never become project instructions."""
    result = {}
    for name in (*REFERENCES, *(f"flows/{flow}.md" for flow in FLOWS)):
        result[f".aicif/{name}"] = file_path(BASE, f"references/{name}").read_bytes()
    for name in SCRIPTS:
        result[f".aicif/{name}"] = file_path(BASE, f"scripts/{name}").read_bytes()

    for skill in ("aicif", *(f"aicif-{flow}" for flow in FLOWS)):
        relative = f"skills/{skill}/SKILL.md"
        source = file_path(BASE, relative).read_text(encoding="utf-8")
        header, separator, body = source.partition("\n---\n")
        if not separator or f"\nname: {skill}\n" not in header or "../../references/core.md" not in body:
            raise ValueError(f"Incomplete skill: {relative}")
        body = body.replace("](../../references/", "](../../../.aicif/")
        data = (header + separator + "\n" + SCOPE + "\n" + body).encode()
        for agent in agents:
            folder, _ = TARGETS[agent]
            result[f"{folder}/{relative}"] = data
    return result


def atomic(path, data):
    if data is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
        except BaseException:
            stream.close()
            tmp.unlink()
            raise
    try:
        tmp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def configuration(args, state):
    agents = list(TARGETS) if args.agent == "both" else [args.agent]
    if state is None:
        if args.action != "install":
            raise ValueError("Installation not found")
        return {"version": FORMAT, "agents": agents, "auto": args.auto, "headers": {}}

    config = json.loads(state)
    if config.get("version") != FORMAT:
        raise ValueError("Different installer format. Use the original installer to check or remove it.")
    if config.get("agents") not in (list(TARGETS), ["codex"], ["claude"]):
        raise ValueError("Unknown installation")
    if not isinstance(config.get("auto"), bool) or not isinstance(config.get("headers"), dict):
        raise ValueError("Invalid installation state")
    if args.action == "install" and (agents != config["agents"] or args.auto != config["auto"]):
        raise ValueError("Different mode already installed. Preview remove before switching.")
    return config


def instructions(key, before, config, fresh, removing):
    source = before or b""
    source.decode("utf-8")
    if fresh:
        if MARK in source or b"\x00" in source:
            raise ValueError(f"Check existing instructions: {key}")
        config["headers"][key] = [before is None, bool(source), b"\r\n" in source]
    created, separate, crlf = config["headers"][key]
    newline = b"\r\n" if crlf else b"\n"
    prefix = newline * 2 if separate else b""
    block = prefix + newline.join(BLOCK.encode().splitlines()) + newline
    if fresh:
        return source + block
    if source.count(block) != 1 or source.count(MARK) != 2:
        raise ValueError(f"Instruction block changed: {key}")
    if removing:
        rest = source.replace(block, b"", 1)
        return None if created and not rest else rest
    return before


def plan(root, args):
    state = read(root, STATE)
    fresh = state is None
    config = configuration(args, state)
    removing = args.action == "remove"
    agents = config["agents"]
    if not removing:
        # The profile belongs to the project. Check the path, never copy its contents.
        file_path(root, ".aicif/local.md")

    changes = []
    for key, data in payload(agents).items():
        before = read(root, key)
        if fresh and before is not None:
            raise ValueError(f"Existing file: {key}")
        if not fresh and before != data:
            raise ValueError(f"Missing or modified managed file: {key}")
        if fresh or removing:
            changes.append((key, before, None if removing else data))

    if config["auto"]:
        for agent in agents:
            _, key = TARGETS[agent]
            override = "AGENTS.override.md" if agent == "codex" else ".claude/CLAUDE.md"
            if not removing and file_path(root, override).exists():
                raise ValueError(f"{override} present. Use skills-only mode.")
            before = read(root, key)
            after = instructions(key, before, config, fresh, removing)
            if before != after:
                changes.append((key, before, after))

    if fresh:
        changes.append((STATE, None, (json.dumps(config, indent=2) + "\n").encode()))
    elif removing:
        changes.append((STATE, state, None))
    return config, changes


def apply_changes(root, changes):
    done = []
    try:
        for key, before, after in changes:
            if read(root, key) != before:
                raise ValueError(f"Concurrent edit: {key}")
            atomic(file_path(root, key), after)
            done.append((key, before, after))
    except BaseException:
        for key, before, after in reversed(done):
            if read(root, key) == after:
                atomic(file_path(root, key), before)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "check", "remove"])
    parser.add_argument("project", type=Path)
    parser.add_argument("--agent", choices=["both", *TARGETS], default="both",
                        help="clients to install (default: both)")
    parser.add_argument("--auto", action="store_true", help="also append scoped instructions on install")
    parser.add_argument("--apply", action="store_true", help="write changes (default: preview)")
    args = parser.parse_args()
    if args.project.is_symlink():
        raise ValueError("Choose the project directory directly, without a symbolic link")
    root = args.project.resolve(strict=True)
    if not root.is_dir() or root == Path(root.anchor) or root == Path.home().resolve():
        raise ValueError("Choose a project directory")
    config, changes = plan(root, args)
    print(root)
    if not changes:
        print("OK", config["agents"], "auto" if config["auto"] else "skills-only")
        return
    for key, before, after in changes:
        action = "DELETE" if after is None else "CREATE" if before is None else "EDIT"
        print(action, key)
    if not args.apply:
        print("Preview only. Repeat with --apply to write.")
        return
    apply_changes(root, changes)
    print("Done")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise SystemExit("Stopped: " + str(error))
