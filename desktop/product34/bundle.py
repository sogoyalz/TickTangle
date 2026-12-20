"""Build a private, manifest-only recovery archive in a new directory."""
import hashlib
import io
import json
import os
import stat
import tarfile
import tempfile
from pathlib import Path
from verify_release import base, digest, files, verify


def package(parent):
    os.umask(0o077)
    parent = Path(parent).absolute()
    if any(p.is_symlink() for p in (parent, *parent.parents)):
        raise ValueError('Indirect backup destination')
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    names = [n for n in files if '/' not in n] + ['release.json']
    for name in names:
        if not stat.S_ISREG((base/name).lstat().st_mode):
            raise ValueError('Expected a regular release file')
    manifest = (base/'release.json').read_bytes()
    verify()
    pins = json.loads(manifest)
    with tempfile.TemporaryDirectory(dir=parent) as work:
        folder = Path(work)
        out = folder/'TickTangle.tar.gz'
        with tarfile.open(out, 'x:gz', compresslevel=2) as archive:
            for name in names:
                info = tarfile.TarInfo(name)
                info.mode = 0o700 if name in ('query','Open-TickTangle.command') else 0o600
                if name == 'release.json':
                    data = manifest
                else:
                    fd = os.open(base/name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                    with os.fdopen(fd,'rb') as src:
                        if not stat.S_ISREG(os.fstat(fd).st_mode):
                            raise ValueError('Invalid release member')
                        data = src.read()
                    if hashlib.sha256(data).hexdigest() != pins[name]:
                        raise ValueError('Release changed while backing up')
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
        with tarfile.open(out,'r:gz') as archive:
            if archive.getnames() != names:
                raise ValueError('Unexpected backup inventory')
            for member in archive:
                if not member.isfile() or hashlib.sha256(archive.extractfile(member).read()).hexdigest() != (
                        hashlib.sha256(manifest).hexdigest() if member.name=='release.json' else pins[member.name]):
                    raise ValueError('Damaged backup member')
        (folder/'SHA256SUMS').write_text(digest(out)+'  '+out.name+'\n')
        target = parent/('recovery-'+os.urandom(8).hex())
        folder.rename(target)
        return target


if __name__ == '__main__':
    print(package(base.parents[2]/'TickTangle-private'/'v1.0.5'))
