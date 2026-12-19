import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import host_preflight as host


class Diagnostics(unittest.TestCase):
    def test_restricted_linux_topology(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/"cpu2/topology"
            path.mkdir(parents=True)
            (path/"thread_siblings_list").write_text("2,6\n")
            (path.parent/"node1").mkdir()
            rows = host.linux({2,3},root)
            self.assertEqual(set(rows),{2,3})
            self.assertEqual(rows[2]["nodes"],["node1"])
            self.assertEqual(rows[2]["thread_siblings_list"],"2,6")
            self.assertIsNone(rows[3]["core_id"])

    def test_no_automatic_promotion(self):
        with patch.object(host.platform,"system",return_value="Darwin"), patch.object(host,"sysctl",return_value=None):
            receipt = host.inspect(Path.cwd())
            self.assertIsNone(receipt["physical_cpus"])
            self.assertFalse(receipt["controlled"])
            self.assertEqual(receipt["decision"],"development_only")
