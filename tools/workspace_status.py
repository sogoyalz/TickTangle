"""Show local progress without running code from a workspace or trusting a receipt."""
import argparse
import json
from pathlib import Path
import re
import sys

from workspace import STAGES
from workspace_core import offline_review, require


def state(path):
    """A live writer can be between writes. Treat partial lines as unfinished."""
    try:
        raw = offline_review.read(path)
        lines = raw.splitlines()
        if not raw.endswith(b'\n') or len(lines) != 2:
            return 'unfinished'
        start, end = map(json.loads, lines)
        require(start['step'] == path.stem and isinstance(start['command'], list),
                'inconsistent start record')
        if end['status'] == 'complete' and end.get('exit') == 0:
            return 'complete'
        if end['status'] in ('failed','interrupted','error'):
            return end['status']
    except (ValueError, KeyError, TypeError, OSError):
        pass
    return 'invalid'


def snapshot(folder):
    require(folder.is_dir() and folder.resolve() == folder.absolute(), 'expected direct workspace path')
    rows = []
    for kind in (*STAGES, 'crosscheck'):
        for stage in sorted(folder.glob(kind+'*')):
            if not re.fullmatch(kind+r'(-[1-9][0-9]*)?', stage.name):
                continue
            require(stage.is_dir() and not stage.is_symlink(), 'indirect or invalid stage')
            logs = stage/'logs'
            require(not logs.is_symlink(), 'indirect logs folder')
            jobs = {p.stem:state(p) for p in sorted(logs.glob('*.jsonl'))}
            pending = {k:v for k,v in jobs.items() if v != 'complete'}
            if (stage/'failure.json').exists() or any(s != 'unfinished' for s in pending.values()):
                outcome = 'failed or damaged'
            elif pending or not (stage/'receipt.json').is_file() or not jobs:
                outcome = 'unfinished'
            else:
                outcome = 'receipt present, unverified'
            rows.append(dict(stage=stage.name, status=outcome,
                             finished=len(jobs)-len(pending), outstanding=pending))
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workspace', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(snapshot(args.workspace), indent=2))
    except (ValueError, OSError) as error:
        sys.exit(str(error))
