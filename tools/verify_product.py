"""Reconstruct both private workspace pages and reconcile them with their sealed inputs."""
import argparse
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import offline_review as io
import replay_cost
import workspace
from workspace_core import ROOT, checksum, require

# Only import the checkout's packager. Never load code from a result directory.
sys.path.insert(0, str(ROOT/'website'))
from bundle import bundle, REPORT_SCOPES


def check_markers(raw, name):
    for marker in (b'/Users/', b'/home/', b'file:///', b'PRIVATE KEY-----'):
        require(marker not in raw, f'local path or key marker in {name}')


def pages(product, measure, cost_pin):
    for name in ('hardware.json', 'native.json'):
        require(io.read(product/name) == io.read(measure/name), f'different measurement in {name}')
    payload = json.loads(json.loads(io.read(product/'hardware.json'))['payload'])
    require(payload['cost_receipt_sha256'] == cost_pin and
            io.encode(payload['cost']) == io.read(measure/'replay-cost/report.json'),
            'embedded cost differs from verified measurements')
    for name, kinds in [(workspace.HTML, REPORT_SCOPES), ('portable.html', ('study', 'portfolio'))]:
        expected = bundle({k:product/(k+'.json') for k in kinds}).encode()
        require(io.read(product/name) == expected, f'page regeneration differs for {name}')
        check_markers(expected, name)


def package(product, core, pin, source):
    import private_bundle
    path = product/workspace.ARCHIVE
    manifest = private_bundle.inspect(path, pin)
    require(checksum(product/'repeat.zip') == pin, 'repeat archive differs')
    require(manifest['files']['source/SOURCE_MANIFEST.json'] == source,
            'packaged source differs from core')
    paper = core/'first/tree/paper-check/wide'
    with ZipFile(path) as archive:
        for name in archive.namelist():
            raw = archive.read(name)
            check_markers(raw, name)
            if name == workspace.HTML:
                require(raw == io.read(product/'portable.html'), 'portable page differs from ZIP')
            elif name.startswith('paper/'):
                require(raw == io.read(paper/name[6:]), 'packaged study differs from core')
            elif name.startswith('source/'):
                require(raw == io.read(core/name), 'packaged file differs from core')
    return len(manifest['files'])


def verify(folder, pin, reference=None):
    paths, records = workspace.chain(folder, pin)
    require('product' in paths, 'product or browser receipt required')
    cost_pin = records['measure']['details']['cost_pin']
    cost = paths['measure']/'replay-cost'
    replay_cost.verify(cost, {'current':paths['core']/'first/tree/build'}, cost_pin)
    if 'warmup_pin' in records['measure']['details']:
        import warmup
        pin_warm = records['measure']['details']['warmup_pin']
        raw = warmup.verify(paths['core']/'first/tree/build', paths['measure']/'warmup', pin_warm)
        data = json.loads(json.loads(io.read(paths['measure']/'hardware.json'))['payload'])
        require(data['warmup_receipt_sha256'] == pin_warm and io.encode(data['warmup']) == io.encode(raw),
                'embedded warm-up evidence differs from verified measurements')
    product = paths['product']
    details = records['product']['details']
    other = details['reference_pin']
    require((reference is None)==(other is None),'supply the original reference path for paired reviews only')
    import boundary_review
    expected = boundary_review.render(paths['core']/'first/tree/build',paths['measure']/'warmup',
                                      records['measure']['details']['warmup_pin'],
                                      (reference.absolute(),other) if reference else None)
    require(io.read(product/'boundary.json')==expected and json.loads(expected)['sha256']==details['boundary'],
            'timeline differs from the validated producer and worker clocks')
    pages(product, paths['measure'], cost_pin)
    require(details['html'] == checksum(product/workspace.HTML), 'wrong offline page digest')
    count = package(product, paths['core'], details['archive'], records['core']['source'])
    # Detect changes during reconstruction. No stage is modified by this check.
    workspace.chain(folder, pin)
    return dict(verified_files=count, rebuilt_pages=2, browser_checked='browser' in paths,
                archive=details['archive'], cost_pin=cost_pin, release_authorized=False)


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--pin', required=True)
    parser.add_argument('--reference',type=Path)
    args = parser.parse_args()
    print(io.encode(verify(args.folder.absolute(), args.pin, args.reference)).decode(), end='')
