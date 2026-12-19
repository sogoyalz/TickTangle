"""Package the static workspace for direct, offline use. No user files are included."""
import argparse
import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parent / "build/TickTangle.html"
REPORT_SCOPES = {"boundary":"synthetic_boundary","native":"synthetic_development", "study":"synthetic",
                 "hardware":"synthetic_repeat", "portfolio":"private_synthetic_handoff"}


def embedded_reports(paths):
    records = {}
    for kind, path in paths.items():
        record = json.loads(path.read_bytes())
        payload = record["payload"]
        parsed = json.loads(payload)
        scope = REPORT_SCOPES[kind]
        if (set(record) != {"payload", "sha256"} or parsed.get("schema") != 1
                or parsed.get("scope") != scope or parsed.get("kind") != kind
                or hashlib.sha256(payload.encode("utf-8")).hexdigest() != record["sha256"]):
            raise ValueError("invalid synthetic evidence envelope")
        records[kind] = record
    return "globalThis.TT_EVIDENCE = " + json.dumps(records, ensure_ascii=True).replace("<", "\\u003c") + ";\n"


def bundle(reports=None):
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    scripts, pins = [], []
    for name in ("samples.js", "engine.js", "analysis.js", "calendar.js", "sensitivity.js", "timing.js", "timing-ui.js", "shifts.js", "shifts-ui.js", "calendar-ui.js", "visibility.js", "visibility-ui.js", "rivals.js", "rivals-ui.js", "lab-ui.js", "replay-cost.js", "warmup.js", "boundary.js", "probes.js", "final-ui.js", "warsaw-fixture.js", "warsaw.js",
                 "warsaw-ui.js", "evidence-ui.js", "dashboard.js", "app.js"):
        body = (ROOT / name).read_text(encoding="utf-8")
        if name == "evidence-ui.js" and reports:
            body = embedded_reports(reports) + body
        if "</script" in body.lower():
            raise ValueError("unsafe inline script")
        digest = hashlib.sha256(body.encode()).digest()
        pins.append("'sha256-" + base64.b64encode(digest).decode() + "'")
        scripts.append("<script>" + body + "</script>")
        tag = f'<script defer src="{name}"></script>'
        if html.count(tag) != 1:
            raise ValueError(f"missing or duplicate script tag for {name}")
        html = html.replace(tag, '')
    if '<script' in html.lower() or html.count("script-src 'self'") != 1 or html.count('</body>') != 1:
        raise ValueError("unexpected script or incomplete page template")
    html = html.replace("script-src 'self'", "script-src " + " ".join(pins))
    html = html.replace('</body>', '\n'.join(scripts) + '\n</body>')
    styles = (ROOT / 'style.css').read_text(encoding="utf-8")
    html = html.replace('<link rel="stylesheet" href="style.css">', '<style>' + styles + '</style>')
    logo = base64.b64encode((ROOT / 'mark.svg').read_bytes()).decode()
    return html.replace('"mark.svg"', '"data:image/svg+xml;base64,' + logo + '"')


def publish(output, content):
    # A failed write cannot strand a fixed staging name or replace a good build.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                    prefix=output.name + ".", delete=False) as stream:
        staging = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            staging.replace(output)
        finally:
            staging.unlink(missing_ok=True)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for kind in REPORT_SCOPES:
        parser.add_argument("--"+kind, type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    reports = {kind:path for kind in REPORT_SCOPES if (path := getattr(args, kind))}
    content = bundle(reports)
    args.output.parent.mkdir(exist_ok=True)
    publish(args.output, content)
    print(args.output)
