"""Ensure a failed offline build leaves the previous app available."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import bundle


class BuildSafety(unittest.TestCase):
    def test_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/"app.html"
            target.write_text("previous")
            stale = Path(folder)/"app.html.tmp"
            stale.write_text("other build")
            for method in ("os.fsync", "pathlib.Path.replace"):
                with patch(method, side_effect=OSError("simulated disk failure")):
                    with self.assertRaises(OSError):
                        bundle.publish(target, "partial")
                self.assertEqual(target.read_text(), "previous")
                self.assertEqual(set(target.parent.iterdir()), {target, stale})
            bundle.publish(target, "next")
            self.assertEqual(target.read_text(), "next")
            self.assertEqual(target.stat().st_mode & 0o077, 0)
            self.assertEqual(stale.read_text(), "other build")

    def test_missing_script(self):
        original = Path.read_text
        def missing(path, *args, **kwargs):
            text = original(path, *args, **kwargs)
            return text.replace('src="engine.js"', 'src="missing.js"') if path.name=="index.html" else text
        with patch.object(Path, "read_text", missing):
            with self.assertRaisesRegex(ValueError, "engine.js"):
                bundle.bundle()

    def test_repeatable(self):
        html = bundle.bundle()
        self.assertEqual(html, bundle.bundle())
        self.assertNotIn('globalThis.TT_DAY=', html)
        self.assertNotIn('<script defer src=', html)


if __name__ == "__main__":
    unittest.main()
