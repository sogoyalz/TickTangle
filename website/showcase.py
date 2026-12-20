"""Build a standalone synthetic site without importing any local reports."""
from pathlib import Path
import os
from bundle import ROOT, bundle, publish

if __name__ == "__main__":
    os.umask(0o077)
    site = ROOT.parent / "build" / "showcase"
    site.mkdir(parents=True, exist_ok=True)
    if site.is_symlink() or any(p.is_symlink() or not p.is_file() or
            p.name not in {"index.html", "workspace.html"} for p in site.iterdir()):
        raise SystemExit("Expected a dedicated showcase directory")
    publish(site / "workspace.html", bundle())
    publish(site / "index.html", (ROOT / "showcase.html").read_text(encoding="utf-8"))
    print(site / "index.html")
