import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from secure_site import ROOT, build, validate_landing


class DeploymentTest(unittest.TestCase):
    def test_clean_build_only(self):
        with TemporaryDirectory() as tmp:
            site = Path(tmp) / "public"
            build(site)
            self.assertEqual({p.name for p in site.iterdir()},
                             {"index.html", "workspace.html", "vercel.json"})
            rule, = json.loads((site / "vercel.json").read_text())["headers"]
            self.assertEqual(rule["source"], "/(.*)")
            headers = {row["key"]: row["value"] for row in rule["headers"]}
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(headers["Referrer-Policy"], "no-referrer")
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertIn("connect-src 'none'", headers["Content-Security-Policy"])
            with self.assertRaises(FileExistsError):
                build(site)

    def test_unreviewed_change(self):
        html = (ROOT / "showcase.html").read_text(encoding="utf-8")
        for tag in ("style", "script"):
            with self.assertRaises(ValueError):
                validate_landing(html.replace(f"</{tag}>", f"changed</{tag}>"))


if __name__ == "__main__":
    unittest.main()
