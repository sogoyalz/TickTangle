"""Create a fresh, synthetic-only deployment directory with security headers."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re

from bundle import ROOT, publish
from showcase import landing_page, workspace_page

HEADERS = {
    "Content-Security-Policy": "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def validate_landing(html):
    for tag in ("style", "script"):
        blocks = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        if len(blocks) != 1:
            raise ValueError(f"Expected one inline {tag}")
        digest = base64.b64encode(hashlib.sha256(blocks[0].encode()).digest()).decode()
        if f"{tag}-src 'sha256-{digest}';" not in html or "'unsafe-inline'" in html:
            raise ValueError(f"Review the changed {tag} and refresh its CSP hash")


def build(destination):
    landing = landing_page()
    validate_landing(landing)
    workspace = workspace_page()
    if "script-src 'sha256-" not in workspace or "connect-src 'none'" not in workspace:
        raise ValueError("Missing workspace security policy")
    config = {"headers": [{"source": "/(.*)", "headers": [
        {"key": k, "value": v} for k, v in HEADERS.items()
    ]}]}
    destination.mkdir(mode=0o700)
    publish(destination / "index.html", landing)
    publish(destination / "workspace.html", workspace)
    publish(destination / "vercel.json", json.dumps(config))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
