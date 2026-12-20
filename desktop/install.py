"""Install the local viewer from source and a verified private page inventory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from restore import base, build, slot

PAGES = ['index.html','compare.html','placement.html','home.html','replay.html'] + [
    f'day-{d}.html' for d in '08 09 10 11 12 16 17 18'.split()]
INPUTS = ['../product26/'+n for n in ('sessions.tsv','sources.json','pins.json')]
SOURCES = '''Open-TickTangle.command server.py storage.py fast.py monitor.py verify_release.py
release_test.py seal.py bundle.py hardening_test.py README.md browser.cjs browser.sh
check.py diagnostics.py limits.py measure.py storage_test.py panel.js panel.html polish.css
quick.html quick.js package.py'''.split()


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected regular file: '+path.name)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(pages, expected, target, portable=False):
    os.umask(0o077)
    if target.exists() or target.is_symlink():
        raise FileExistsError('Preserving existing installation')
    manifest = pages/'release.json'
    if pages.is_symlink() or digest(manifest) != expected:
        raise ValueError('Page inventory mismatch')
    raw = manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('Manifest changed during installation')
    pins = json.loads(raw)
    for key in INPUTS:
        if digest(build/key.removeprefix('../')) != pins[key]:
            raise ValueError('Local index inventory mismatch')
    values = json.loads((build/'desktop-local.json').read_text())
    template = (base/'product34/indexed.py.private-in').read_text()
    indexed = slot.sub(lambda m:values[m[1]],template).encode()
    if hashlib.sha256(indexed).hexdigest() != pins['indexed.py']:
        raise ValueError('Installation bindings do not match the verified reader')
    (build/'product29').mkdir(mode=0o700,exist_ok=True)
    if (build/'product29').is_symlink():
        raise ValueError('Indirect workspace directory')
    with tempfile.TemporaryDirectory(dir=build) as tmp, tempfile.TemporaryDirectory(dir=build) as runtime:
        work = Path(tmp)
        stage = Path(runtime)
        for name in PAGES:
            if digest(pages/name) != pins[name]:
                raise ValueError('Historical page mismatch')
            shutil.copyfile(pages/name,stage/name)
            if digest(stage/name) != pins[name]:
                raise ValueError('Changed installation')
        for name in SOURCES:
            src=base/'product34'/name
            digest(src)
            shutil.copy(src,stage/name)
        (stage/'indexed.py').write_bytes(indexed)
        native = work/'native'
        subprocess.run(['cmake','-S',base,'-B',native,'-DCMAKE_BUILD_TYPE=Release',
                        '-DUSE_OPENSSL='+('ON' if portable else 'OFF')],check=True)
        subprocess.run(['cmake','--build',native,'--config','Release','--parallel','4'],check=True)
        subprocess.run(['ctest','--test-dir',native,'-C','Release','--output-on-failure','--no-tests=error'],check=True)
        subprocess.run(['cmake','--install',native,'--config','Release','--prefix',stage],check=True)
        for script in ['seal.py','verify_release.py','release_test.py','hardening_test.py']:
            subprocess.run([sys.executable,'-B',script],cwd=stage,check=True)
        if target.exists() or target.is_symlink():
            raise FileExistsError('Install destination changed')
        stage.rename(target)
    print(target/'Open-TickTangle.command')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages',type=Path,default=build/'product34')
    parser.add_argument('--pin',required=True,help='Separately verified page inventory SHA-256')
    parser.add_argument('--openssl',action='store_true')
    args=parser.parse_args()
    install(args.pages,args.pin,build/'product34-1.0.2',args.openssl)
