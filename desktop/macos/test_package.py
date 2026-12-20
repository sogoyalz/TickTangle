"""Exercise the packaged application and ensure extra or altered resources fail."""
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import zipfile

from build import FILES, ROOT, VERSION, run, verify


def rejected(app):
    try:
        verify(app)
    except (ValueError, subprocess.CalledProcessError):
        return
    raise AssertionError('Unexpected package accepted')


def main():
    archive = ROOT / 'build' / f'TickTangle-{VERSION}-macOS-local.zip'
    with zipfile.ZipFile(archive) as z:
        expected = ['TickTangle.app/Contents/' + name for name in sorted(FILES)]
        if z.namelist() != expected or z.testzip():
            raise ValueError('Unexpected archive contents')
    with tempfile.TemporaryDirectory() as temp:
        run('ditto', '-x', '-k', archive, temp)
        app = Path(temp).resolve() / 'TickTangle.app'
        verify(app)
        for arch in ('arm64', 'x86_64'):
            rights = subprocess.check_output(['codesign', '-d', '--arch', arch,
                                              '--xml', '--entitlements', '-', app])
            if plistlib.loads(rights) != {'com.apple.security.app-sandbox': True, 'com.apple.security.network.client': True,
                    'com.apple.security.files.user-selected.read-write': True}:
                raise ValueError('Unexpected sandbox permissions')
        run(app / 'Contents/MacOS/TickTangle', '--self-test')
        resources = app / 'Contents/Resources'
        extra = resources / 'extra'
        extra.write_bytes(b'fixture')
        rejected(app)
        extra.unlink()
        extra.symlink_to(resources / 'Replay.html')
        rejected(app)
        extra.unlink()
        (resources / 'Replay.html').write_bytes(b'changed')
        rejected(app)
    print('Archive inventory, sandbox, replay, extra files, links and altered page passed')


if __name__ == '__main__':
    os.umask(0o077)
    main()
