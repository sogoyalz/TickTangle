import unittest
from unittest.mock import patch
import sys
from pathlib import Path
import tempfile

import coverage_review as review


class ProfileChecks(unittest.TestCase):
    def test_serial_dump_requires_matching_export_diagnostics(self):
        warning = "warning: 2 functions have mismatched data"

        def simulate(program, action, *args, diagnostics, **options):
            if action == "export":
                return '{"data":[]}'
            self.assertEqual((program, action), ("llvm-cov", "report"))
            self.assertIn("-dump", args)
            self.assertIn("--num-threads=1", args)
            self.assertTrue(options["discard_debug_output"])
            diagnostics.append(warning)

        with patch.object(review, "llvm", simulate):
            with self.assertRaisesRegex(ValueError, "different report diagnostics"):
                review.hit_map(["example"], "profile", [])

    def test_nontext_debug_output_does_not_hide_warnings(self):
        command = (sys.executable,"-B","-c",
                   "import os; os.write(1,bytes([154])); os.write(2,b'unexpected warning')")
        messages = []
        review.llvm(*command,diagnostics=messages,discard_debug_output=True)
        self.assertEqual(messages,["unexpected warning"])
        with self.assertRaisesRegex(ValueError,"unexpected warning"):
            review.llvm(*command,discard_debug_output=True)
        with self.assertRaises(UnicodeDecodeError):
            review.llvm(*command)

    def test_ambiguous_identity(self):
        choices = {"a":{"main","shared","f"},"b":{"main","shared","g"}}
        self.assertEqual(review.match({"main","f"},choices),"a")
        for names in (set(),{"main","shared"},{"main","x"}):
            with self.assertRaises(ValueError):
                review.match(names,choices)

    def test_unexplained_warnings(self):
        local = {"a":{"without_counters":["x","y"]}}
        base = ["warning: 2 functions have mismatched data"]
        base += [f"hash-mismatch: No profile record found for '{s}' with hash = 0x0" for s in ("x","y")]
        review.check_diagnostics(local,base,{"x","y"})
        for bad in (base[:-1],base[:2]+[base[1]],base[:2]+[base[2][:-1]+"1"],["unknown"]):
            with self.assertRaises(ValueError):
                review.check_diagnostics(local,bad,{"x","y"})
        with self.assertRaises(ValueError):
            review.check_diagnostics(local,base,{"x"})

    def test_raw_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prof = root/"raw"
            prof.mkdir()
            exe = root/"exe"
            exe.write_bytes(b"x")
            exe.chmod(0o700)
            with self.assertRaises(ValueError):
                review.inventory(root,prof)
            path = prof/"12_0-34.profraw"
            path.touch()
            with self.assertRaises(ValueError):
                review.inventory(root,prof)
            path.write_bytes(b"x")
            self.assertEqual(review.inventory(root,prof)[1]["12_0"],[path])
            (prof/"unrelated").touch()
            with self.assertRaises(ValueError):
                review.inventory(root,prof)

    def test_corrupt_counter(self):
        path = str(review.ROOT/"test.cpp")
        fn = dict(filenames=[path],name="f",count=1,regions=[],branches=[[2,3,2,6,1,0,0,0,4]])
        data = dict(files=[dict(filename=path)],functions=[fn])
        self.assertEqual(len(review.coverage(data)),3)
        fn["count"] = -1
        with self.assertRaises(ValueError):
            review.coverage(data)
        fn["count"] = 1
        data["functions"].append(fn)
        with self.assertRaises(ValueError):
            review.coverage(data)


class Repeatability(unittest.TestCase):
    def test_changed_branch_coordinates(self):
        import json
        from coverage_repeat import compare
        with tempfile.TemporaryDirectory() as directory:
            folders = [Path(directory)/name for name in ('a','b')]
            for folder in folders:
                folder.mkdir()
                (folder/'differences.json').write_text('[]')
                record=dict(checker_sha256='checker',ignored='',counter_shape=folder.name,
                            reconciled_counters=4,raw_profiles={folder.name:'x'})
                (folder/'review.json').write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError,'scope'):
                compare(*folders)
