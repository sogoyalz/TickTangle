"""Build and re-open a private local test zip of the public synthetic app."""
import hashlib
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'website'))
import bundle

VERSION = '1.0.5'
# Review the generated synthetic page before accepting a different digest.
PAGE = 'a3b541c6ea919ac70979581b83b0a7f97298e4277d7432747d9ccebbd6bd1d82'
FILES = {'Info.plist', 'MacOS/TickTangle', 'Resources/Replay.html',
         'Resources/AppIcon.icns', '_CodeSignature/CodeResources'}


def run(*args):
    subprocess.run(args, check=True, timeout=180)


def check_page(data):
    if hashlib.sha256(data).hexdigest() != PAGE:
        raise ValueError('Unexpected replay content. Review synthetic inputs first.')


def verify(app):
    base = app / 'Contents'
    paths = list(app.rglob('*'))
    if app.is_symlink() or any(p.is_symlink() for p in paths):
        raise ValueError('Indirect app member')
    if {str(p.relative_to(base)) for p in paths if p.is_file()} != FILES:
        raise ValueError('Unexpected app inventory')
    check_page((base / 'Resources/Replay.html').read_bytes())
    exe = base / 'MacOS/TickTangle'
    run('codesign', '--verify', '--strict', app)
    for arch in ('arm64', 'x86_64'):
        # Recent lipo versions reject more than one architecture here.
        run('lipo', exe, '-verify_arch', arch)
        libs = subprocess.check_output(['otool', '-arch', arch, '-L', exe], text=True)
        for line in libs.splitlines()[1:]:
            if not line.strip().startswith(('/usr/lib/', '/System/Library/')):
                raise ValueError('Unexpected dynamic dependency')


def build(dest, identity=None):
    if identity is not None and not identity.startswith('Developer ID Application: '):
        raise ValueError('Expected a Developer ID Application identity')
    page = bundle.bundle({}).encode()
    check_page(page)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        work = Path(temp)
        app = work / 'TickTangle.app'
        base = app / 'Contents'
        res = base / 'Resources'
        res.mkdir(parents=True)
        (base / 'MacOS').mkdir()
        (res / 'Replay.html').write_bytes(page)
        icons = work / 'AppIcon.iconset'
        icons.mkdir()
        run('xcrun', 'clang', '-Wall', '-Werror', '-fobjc-arc', '-framework', 'AppKit',
            HERE / 'icon.m', '-o', work / 'icon')
        run(work / 'icon', icons)
        run('iconutil', '-c', 'icns', icons, '-o', res / 'AppIcon.icns')
        info = dict(CFBundleExecutable='TickTangle', CFBundleName='TickTangle',
                    CFBundleIdentifier='com.sogoyalz.ticktangle.synthetic',
                    CFBundlePackageType='APPL', CFBundleIconFile='AppIcon',
                    CFBundleVersion='105', CFBundleShortVersionString=VERSION,
                    LSMinimumSystemVersion='13.0', NSHighResolutionCapable=True)
        (base / 'Info.plist').write_bytes(plistlib.dumps(info))
        run('xcrun', 'clang', '-Wall', '-Werror', '-fobjc-arc', '-O2',
            '-arch', 'arm64', '-arch', 'x86_64', '-mmacosx-version-min=13.0',
            '-framework', 'Cocoa', '-framework', 'WebKit', HERE / 'main.m',
            '-o', base / 'MacOS/TickTangle')
        rights = work / 'sandbox.plist'
        rights.write_bytes(plistlib.dumps({'com.apple.security.app-sandbox': True, 'com.apple.security.network.client': True,
            'com.apple.security.files.user-selected.read-write': True}))
        run('codesign', '--force', '--sign', identity or '-', '--options', 'runtime',
            *(['--timestamp'] if identity else []),
            '--entitlements', rights, app)
        verify(app)
        archive = work / 'local.zip'
        with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
            for name in sorted(FILES):
                z.write(base / name, 'TickTangle.app/Contents/' + name)
        extracted = work / 'extracted'
        run('ditto', '-x', '-k', archive, extracted)
        verify(extracted / app.name)
        os.link(archive, dest)
    return hashlib.sha256(dest.read_bytes()).hexdigest()


if __name__ == '__main__':
    os.umask(0o077)
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--identity', help='Developer ID Application name for timestamped signing')
    identity = parser.parse_args().identity
    variant = 'signed' if identity is not None else 'local'
    target = ROOT / 'build' / f'TickTangle-{VERSION}-macOS-{variant}.zip'
    print(build(target, identity), target)
