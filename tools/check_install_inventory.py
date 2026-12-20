"""Compare a reviewed inventory with the release-bound local source list."""
import argparse
from pathlib import Path
import sys
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'python/analysis'))
import study


def compare(reviewed, sources):
    dates = study.DEV + study.TEST
    study.check_inventory(reviewed, dates)
    if reviewed['scope'] != 'nasdaq_v1' or set(sources) != {d[-2:] for d in dates}:
        raise ValueError('Historical installation and eight dates required')
    for day in dates:
        entry = reviewed['sessions'][day]
        for field in ('source_id','authorization'):
            existing = sources[day[-2:]].get(field)
            if existing and existing != entry[field]:
                raise ValueError('Contradictory source binding on '+day)
        if any(sources[day[-2:]].get(k) != entry[k] for k in
               ('file', 'provider', 'sha256', 'stream_sha256')):
            raise ValueError('Installed source mismatch on '+day)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--pin', required=True)
    parser.add_argument('--release', type=Path, default=ROOT/'build/product34-1.0.5')
    args = parser.parse_args()
    try:
        if args.inventory.is_symlink() or not re.fullmatch('[a-f0-9]{64}',args.pin):
            raise ValueError('Expected a regular inventory and a separate SHA-256 pin')
        reviewed = study.load(args.inventory,args.pin)
        key = '../product26/sources.json'
        pins = study.load(args.release/'release.json')
        compare(reviewed,study.load(args.release/key,pins[key]))
    except (KeyError,ValueError,TypeError,OSError) as error:
        parser.exit(1,'Inventory unverified: '+str(error)+'\n')
    print('Eight reviewed source bindings match. No redistribution rights inferred.')


if __name__ == '__main__':
    main()
