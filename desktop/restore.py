"""Reconstruct the installed sources without copying data or overwriting edits."""
from pathlib import Path
import argparse
import json
import os
import re

base = Path(__file__).resolve().parent
build = base.parent / "build"
slot = re.compile(r"@@(VALUE_[0-9]+)@@")


def restore(check_only):
    os.umask(0o077)
    config = build / "desktop-local.json"
    if not config.is_file():
        raise SystemExit("The private installation bindings are required.")
    values = json.loads(config.read_text())
    if not isinstance(values, dict) or not all(
        isinstance(v, str) and re.fullmatch(r"[0-9]+|[a-f0-9]{64}|[A-Za-z ]+\.", v)
        for v in values.values()
    ):
        raise SystemExit("Invalid local bindings")
    pending = []
    count = 0
    for path in sorted(base.glob("product*/**/*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(base)
        if rel.parts[0] == 'product34':
            rel = Path('product34-1.0.5', *rel.parts[1:])
        target = build / rel
        content = path.read_bytes()
        if path.suffix == ".private-in":
            target = target.with_suffix("")
            content = slot.sub(lambda m: values[m[1]], content.decode()).encode()
        if build.resolve() not in target.resolve().parents or target.is_symlink():
            raise SystemExit("Unsafe destination")
        if target.exists() or check_only:
            if not target.is_file() or target.read_bytes() != content:
                raise SystemExit(f"Missing or changed file: {target.name}")
        else:
            pending.append((path, target, content))
        count += 1
    for path, target, content in pending:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as output:
            output.write(content)
        target.chmod(0o700 if path.stat().st_mode & 0o100 else 0o600)
    print(f"{count} sources checked, {len(pending)} created")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    restore(parser.parse_args().check)
