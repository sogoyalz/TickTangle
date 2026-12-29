import os
from pathlib import Path
import re
import unittest
from repo_guard import inspect


class RepositoryGuardTest(unittest.TestCase):
    def test_private_paths(self):
        for name in ('build/receipt.md', 'export/market.ITCH', 'tmp/day-09.html',
                     'desktop/product34/home.html', 'backup/desk.sqlite-wal',
                     'traces.tsv', 'secret.p12', '.env.local', 'desktop-local.json'):
            with self.subTest(name=name):
                self.assertIsNotNone(inspect(name, b'sample'))

    def test_reviewed_image(self):
        name = 'docs/images/synthetic-replay.png'
        image = (Path(__file__).resolve().parents[1] / name).read_bytes()
        self.assertIsNone(inspect(name, image))
        self.assertIsNotNone(inspect(name, image + b'changed'))
        self.assertIsNotNone(inspect('other.png', image))

    def test_showcase(self):
        self.assertIsNone(inspect('website/showcase.html', b'<title>Demo</title>'))
        for name in ('website/workspace.html', 'build/showcase/index.html'):
            self.assertIsNotNone(inspect(name, b'<title>Export</title>'))
        self.assertIsNotNone(inspect('website/showcase.html', b'{"sym' + b'bol":"FAKE","ord' + b'ers":[1]}'))

    def test_audit_examples(self):
        self.assertIsNotNone(inspect('personal.txt', b'PASSWORD=' + b'fixture-value-only'))
        self.assertIsNotNone(inspect('archive.json', b'{}'))
        self.assertIsNotNone(inspect('notes.md', b'{"sym' + b'bol":"FAKE","ord' + b'ers":[1]}'))
        self.assertIsNotNone(inspect('PROJECT_AUDIT.md', b'private'))
        self.assertIsNone(inspect('CMakePresets.json', b'{}'))

    def test_credentials(self):
        marker = b'-----BEGIN ' + b'PRIVATE KEY-----'
        for value in (marker, b'ghp_' + b'x' * 36, b'AKIA' + b'A' * 16,
                      b'password=' + b'"' + b'a' * 20 + b'"',
                      b'https://' + b'user:secret' + b'@example.org'):
            self.assertIsNotNone(inspect('example.md', value))
        test = 'tools/test_verify_product.py'
        fixture = b"b'" + marker + b"'"
        self.assertIsNone(inspect(test, fixture))
        self.assertIsNotNone(inspect(test, fixture + b'\n' + marker + b'\nabc'))

    def test_generated_content(self):
        for data in (b'x\x00y', b'x' * 2097153, b'/Users/' + b'person/replay'):
            self.assertIsNotNone(inspect('note.md', data))
        self.assertIsNone(inspect('website/index.html', b'<main>Replay</main>'))

    def test_source_pack_includes_every_header(self):
        root = Path(__file__).resolve().parents[1]
        listed = set((root/"tools/synthetic-files.txt").read_text().splitlines())
        for name in sorted(listed):
            if name.endswith((".cpp", ".hpp")):
                for header in re.findall(r'#include "([^"]+)"', (root/name).read_text()):
                    beside = os.path.normpath(Path(name).parent/header)
                    self.assertTrue({beside, "include/"+header} & listed, f"{name} needs {header}")


if __name__ == '__main__':
    unittest.main()
