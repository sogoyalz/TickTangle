"""Install the local viewer from source and a verified private page inventory."""
import argparse
import base64
import re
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


def add_notice(page):
    """Update only the verified workspace script and its corresponding CSP pin."""
    text = page.read_text(encoding='utf-8')
    scripts = [s for s in re.findall(r'<script>(.*?)</script>',text,re.S)
               if 'async function workspace(body)' in s]
    if len(scripts) != 1:
        raise ValueError('Unknown workspace page')
    script = scripts[0]
    pos = script.index(' return data;',script.index('async function workspace(body)'))
    revised = script[:pos] + (base/'recovery_notice.js').read_text() + script[pos:]
    def pin(body):
        return 'sha256-' + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
    if text.count(pin(script)) != 1:
        raise ValueError('Unexpected workspace script pin')
    page.write_text(text.replace(pin(script),pin(revised)).replace(script,revised),encoding='utf-8')


def inventory():
    paths = [base/'product34'/name for name in SOURCES]
    paths += [base/name for name in ('install.py','restore.py','query.cpp','CMakeLists.txt',
                                     'test_reader.py','recovery_notice.js','product34/indexed.py.private-in')]
    paths += list((base.parent/'include').rglob('*.hpp')) + [base.parent/'src/orderbook/order_book.cpp']
    paths += [base.parent/'src/decoder'/f for f in ('itch_header.cpp','itch_message.cpp','order_delta.cpp','wire_integer.hpp')]
    return {str(p.relative_to(base.parent)): digest(p) for p in paths}


def install(pages, expected, target, portable=False):
    os.umask(0o077)
    if target.exists() or target.is_symlink():
        raise FileExistsError('Preserving existing installation')
    snapshot = inventory()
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
        for name in ('home.html','placement.html','compare.html','replay.html'):
            add_notice(stage/name)
        for name in SOURCES:
            src=base/'product34'/name
            digest(src)
            shutil.copy(src,stage/name)
        (stage/'indexed.py').write_bytes(indexed)
        (stage/'source-inventory.json').write_text(json.dumps(
            dict(version='1.0.5', pages=expected, sources=snapshot),sort_keys=True))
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
        if snapshot != inventory() or any(digest(stage/name) != snapshot['desktop/product34/'+name] for name in SOURCES):
            raise ValueError('Installation source drift')
        stage.rename(target)
    print(target/'Open-TickTangle.command')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages',type=Path,default=build/'product34')
    parser.add_argument('--pin',required=True,help='Separately verified page inventory SHA-256')
    parser.add_argument('--openssl',action='store_true')
    args=parser.parse_args()
    install(args.pages,args.pin,build/'product34-1.0.5',args.openssl)
