"""Offline repository checks. Never print matched content or file contents."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_HTML = {
    'website/index.html', 'website/showcase.html', 'tools/control_center.html', 'desktop/product25/explorer.html',
    'desktop/product26/panel.html', 'desktop/product27/template.html',
    'desktop/product28/template.html', 'desktop/product31/panel.html',
    'desktop/product34/panel.html', 'desktop/product34/quick.html',
}
SECRET = re.compile(
    rb'-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|'
    rb'(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|xox[baprs]-)[a-zA-Z0-9_-]{20,}|'
    rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|'
    rb'https?://[^/\s:@]+:[^/\s@]+@|'
    rb'(?i:\b(?:api[_-]?key|password|client[_-]?secret|access[_-]?token)\s*[:=]\s*["\x27][^"\x27\s]{12,}["\x27])')
PRIVATE = re.compile(
    r'(^|/)(?:build|data|results|exports|downloads|private|\.aws|\.ssh|docs/audit|docs/remediation/evidence)/|'
    r'(^|/)(?:\.env(?:\..*)?|\.netrc|credentials\.json|secrets\.json|desktop-local\.json|id_rsa|id_ed25519)$|'
    r'\.(?:sqlite\w*|db)(?:-.*)?$|\.(?:pem|key|p12|pfx|log|itch|h5|hdf5|pcap\w*|parquet|bin|zip|gz|tar|zst|csv|tsv|jsonl|ndjson)$|'
    r'^desktop/product\d+/.*\.json$', re.I)


def inspect(name, data):
    lower = name.lower()
    if lower in {'project_audit.md','final_engineering_audit.md','final_remediation_report.md','release_candidate_verification.md'} or (lower.endswith('.json') and name not in {
        'CMakePresets.json','configs/placement.synthetic.lock.json',
        'docs/remediation/inventory.template.json'
    }):
        return 'unreviewed structured export or private audit'
    if re.search(rb'(?im)^\s*(?:export\s+)?(?:[a-z0-9]+_)*(?:password|api_key|secret|token|access_key)\s*[:=]\s*[a-z0-9_./+~=-]{10,}\s*(?:#.*)?$', data):
        return 'possible unquoted credential'
    if re.search(rb'"(?:symbol|ticker)"\s*:',data,re.I) and re.search(
            rb'"(?:orders|ordinals|order_id|raw|book)"\s*:',data,re.I):
        return 'possible embedded market export'
    if (lower != 'docs/native_development_pairs.csv' and PRIVATE.search(lower)
            or lower.endswith('.html') and name not in ALLOWED_HTML):
        return 'private or generated path'
    # Only this reviewed synthetic screenshot may bypass the binary rejection.
    if name == 'docs/images/synthetic-replay.png':
        if hashlib.sha256(data).hexdigest() != '897be4c3467543a2b0678ef93898458c551e8bb8439bc8584eaf0ca48d778e1e':
            return 'unreviewed screenshot'
        return None
    if b'\0' in data or len(data) > 2 * 1024 * 1024:
        return 'binary or oversized file'
    # The packaging test uses a quoted header as a rejection fixture.
    if name == 'tools/test_verify_product.py':
        data = data.replace(b"b'-----BEGIN " + b"PRIVATE KEY-----'", b'')
    if SECRET.search(data):
        return 'possible credential'
    if re.search(rb'/(?:Users|home)/[\w.-]+/', data):
        return 'personal directory'
    if b'@@VALUE_' in data and not name.endswith('.private-in') and name != 'tools/repo_guard.py':
        return 'unexpected private template'
    return None


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def objects(history):
    if history:
        for entry in git('rev-list', '--objects', '--all').splitlines():
            oid, _, name = entry.partition(b' ')
            yield oid, name.decode(errors='replace'), False
    else:
        for entry in git('ls-files', '--stage', '-z').split(b'\0'):
            if not entry:
                continue
            meta, name = entry.split(b'\t', 1)
            mode, oid, stage = meta.split()
            yield oid, name.decode(errors='replace'), mode not in (b'100644', b'100755') or stage != b'0'


def main(history):
    errors = count = 0
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=ROOT,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        for oid, name, bad_mode in objects(history):
            proc.stdin.write(oid + b'\n')
            proc.stdin.flush()
            _, kind, size = proc.stdout.readline().split()
            size = int(size)
            data = proc.stdout.read(min(size, 2097153))
            left = size - len(data)
            while left:
                chunk = proc.stdout.read(min(left, 65536))
                if not chunk:
                    raise RuntimeError('Incomplete object')
                left -= len(chunk)
            if proc.stdout.read(1) != b'\n':
                raise RuntimeError('Incomplete object')
            if kind == b'tree':
                continue
            count += 1
            issue = 'unsupported index entry' if bad_mode else inspect(name, data)
            if issue:
                errors += 1
                print(f'{name!r} {oid[:10].decode()} — {issue}')
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError('Object scan failed')
    print(f'{count} objects checked, {errors} findings')
    return int(bool(errors))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--history', action='store_true', help='scan locally reachable Git objects')
    sys.exit(main(parser.parse_args().history))
