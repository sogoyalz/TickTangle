"""Build a standalone synthetic site without importing any local reports."""
from pathlib import Path
import os
import base64
import hashlib
from bundle import ROOT, bundle, publish

def workspace_page():
    # The standalone bundle has no landing page. Only change the paired site.
    return bundle().replace('class="brand" href="#replay"',
                            'class="brand" href="index.html" aria-label="TickTangle home"')


def landing_page():
    preview = (ROOT.parent / "docs/images/synthetic-replay.png").read_bytes()
    if hashlib.sha256(preview).hexdigest() != "897be4c3467543a2b0678ef93898458c551e8bb8439bc8584eaf0ca48d778e1e":
        raise ValueError("Review the synthetic screenshot before publishing")
    html = (ROOT / "showcase.html").read_text(encoding="utf-8")
    return html.replace("../docs/images/synthetic-replay.png",
                        "data:image/png;base64," + base64.b64encode(preview).decode("ascii"))


if __name__ == "__main__":
    os.umask(0o077)
    site = ROOT.parent / "build" / "showcase"
    site.mkdir(parents=True, exist_ok=True)
    if site.is_symlink() or any(p.is_symlink() or not p.is_file() or
            p.name not in {"index.html", "workspace.html"} for p in site.iterdir()):
        raise SystemExit("Expected a dedicated showcase directory")
    publish(site / "workspace.html", workspace_page())
    publish(site / "index.html", landing_page())
    print(site / "index.html")
