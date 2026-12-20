"""Build a reproducible, offline synthetic viewer with no local report inputs."""
from pathlib import Path
import hashlib
import os
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'website'))
import bundle


def build(destination):
    page = bundle.bundle({}).encode('utf-8')
    readme = (b'TickTangle offline demo\nExtract both files. Open TickTangle.html in a desktop browser.\n'
              b'Choose a synthetic session and step through the replay.\n'
              b'Only generated examples are included. No installation or server required.\n'
              b'Historical replay and measured native reports require a separate installation.\n')
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    files = {'TickTangle.html': page, 'README.txt': readme}
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        package = Path(tmp)/'demo.zip'
        with zipfile.ZipFile(package, 'x') as archive:
            for name, content in files.items():
                archive.writestr(zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(package) as archive:
            if archive.namelist() != list(files) or any(archive.read(k)!=v for k,v in files.items()):
                raise ValueError('Portable build verification failed')
        os.link(package, destination)
    return hashlib.sha256(destination.read_bytes()).hexdigest()


if __name__ == '__main__':
    os.umask(0o077)
    path = ROOT/'build'/'TickTangle-synthetic.zip'
    print(build(path),path.name)
