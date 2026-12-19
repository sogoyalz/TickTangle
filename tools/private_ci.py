"""Run local synthetic CI or recheck its sealed evidence without launching a browser."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

import check_boundary_csv
import ci_evidence as evidence
import offline_review as io
import verify_product
import workspace
import workspace_crosscheck
from workspace_core import (PY, ROOT, Runner, checksum, prepare, require, seal,
                            validate, verify_core)

KIND = 'private-ci'
APP = 'TickTangle.html'
GRID = ('manifest.json','summary.csv','transitions.csv')


def inputs():
    paths = [p for p in (ROOT/'tools').iterdir() if p.suffix in ('.py','.cjs')]
    return {**workspace.inputs('browser'),
            **{p.relative_to(ROOT).as_posix():checksum(p) for p in paths}}


def commands(paths, records):
    result = {'tools': [*PY,'-m','unittest','discover','-s','tools']}
    if paths:
        result['timeline'] = ['node','tools/timeline_matrix.cjs', paths['product']/'boundary.json',
                              records['product']['details']['boundary']]
    return result


def reconcile(core, core_record, paths, records, grid):
    require(core_record['source'] == records['core']['source'], 'different product source')
    old = paths['core']/'first'
    require(not core.samefile(paths['core']), 'reproduction needs a separate core')
    match = io.compare(old,core/'first',[records['core']['reviews'][0],core_record['reviews'][0]])
    for name in GRID:
        require(checksum(grid/name)==checksum(paths['tests']/'visibility'/name),
                'changed visibility output '+name)
    return match['matching_files']


def product_results(browser, pins, reference, core, record, grid, logs):
    # Rebuild private pages and check the archive and pinned reference against raw logs.
    report = verify_product.verify(browser,pins['browser'],reference)
    paths, records = workspace.chain(browser,pins['browser'])
    require(report['browser_checked'] and 'browser' in paths, 'browser receipt required')
    matched = reconcile(core,record,paths,records,grid)
    timeline = check_boundary_csv.load(paths['product']/'boundary.json',records['product']['details']['boundary'])
    hardware = workspace.read(paths['measure']/'review/review.json')
    return dict(package=report, browser_steps=evidence.browser_results(paths),
                hardware=evidence.hardware_results(hardware), reproduced_files=matched,
                timeline=evidence.timeline_results(timeline,io.read(logs/'timeline.log')))


def summarize(out, core, pins, browser, reference, runner=None):
    record = verify_core(core,pins['core'])
    builds = evidence.build_results(core)
    paths,records = {},{}
    if browser:
        paths,records = workspace.chain(browser,pins['browser'])
        require('browser' in paths,'browser receipt required')
    jobs = commands(paths,records)
    if runner:
        for name,argv in jobs.items():
            runner.command(name,*argv)
        print('second-compiler',flush=True)
        pins['crosscheck'] = workspace_crosscheck.crosscheck(core,pins['core'],out/'crosscheck')
    cross = validate(out/'crosscheck',pins['crosscheck'],'crosscheck')
    grid = out/'crosscheck/grid'
    require(cross['core_sha256']==pins['core'] and cross['inputs']==workspace.inputs('tests')
            and cross['driver_sha256']==checksum(Path(workspace_crosscheck.__file__))
            and cross['grid']==checksum(grid/'manifest.json'),'crosscheck identity mismatch')
    logs = out/'logs'
    evidence.completed(logs,jobs)
    count = evidence.tests_passed(io.read(logs/'tools.log'))
    app = verify_product.bundle().encode()
    verify_product.check_markers(app,APP)
    if runner:
        io.save(out/APP,app)
    require(io.read(out/APP)==app,'offline app changed')
    product = None
    if browser:
        print('reconstruct-product',flush=True)
        product = product_results(browser,pins,reference,core,record,grid,logs)
    verify_core(core,pins['core'])
    return dict(schema=1,scope='local_synthetic_ci',release_authorized=False,
                transfer_qualified=False,market_evaluated=False,source=record['source'],
                builds=builds,matching_files=record['comparison']['matching_files'],
                tool_tests=count,app_sha256=io.sha(app),grid=cross['grid'],product=product)


def junit(report):
    # The suite records engineering checks. Timing gates are reported separately.
    root = ET.Element('testsuite',name='TickTangle.synthetic',failures='0',errors='0')
    def case(group,name):
        ET.SubElement(root,'testcase',classname=group,name=name)
    for build in report['builds']:
        for name in build['ctest']:
            case(build['compiler']+'.ctest',name)
        for name in build['suites']:
            case(build['compiler']+'.python',name)
    for name in ('tools','deterministic-outputs','native-crosscheck','offline-app'):
        case('local',name)
    if report['product']:
        for name in report['product']['browser_steps']:
            case('retained.browser',name)
        for name in ('package','visibility','timeline','reproduction'):
            case('retained.reconstruction',name)
    root.set('tests',str(len(root)))
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)+b'\n'


def reports(report):
    lines = ['# Local synthetic checks','',
             'Generated inputs only. Hardware transfer and publication remain unapproved.','',
             '| Compiler | CTest passed | Python tests in clean tree |',
             '| --- | ---: | ---: |']
    for build in report['builds']:
        lines.append('| {} {} | {} | {} |'.format(build['compiler'],build['version'],
                     len(build['ctest']),sum(build['suites'].values())))
    lines += ['',f"{report['matching_files']} deterministic files matched across builds. "
              f"{report['tool_tests']} checkout tooling tests passed.",
              '', '[Open the offline synthetic app](TickTangle.html). No host timings are embedded.']
    product = report['product']
    if product:
        lines += ['', '## Previously recorded product', '',
                  f"{product['reproduced_files']} files also matched the earlier study. "
                  f"Verified {len(product['browser_steps'])} retained browser checks and rebuilt "
                  f"{product['package']['rebuilt_pages']} pages. The browser was not relaunched.",
                  '', f"Python reproduced {product['timeline']['exports']} website CSV exports.",
                  '', f"**{product['hardware']['failed']} of {product['hardware']['cells']} "
                  "hardware checks failed.** Timing gates remain separate from the software checks."]
    else:
        lines += ['','No earlier product, browser evidence or measured clocks were checked.']
    return {'summary.json':io.encode(report),'junit.xml':junit(report),
            'REPORT.md':('\n'.join(lines)+'\n').encode()}


def direct(path):
    path = path.absolute()
    require(path.resolve()==path,'use a direct local path')
    return path


def run(out,core,pins,browser,reference,compilers):
    for source in (core,browser,reference):
        if source:
            require(source!=out and source not in out.parents,'keep output outside source evidence')
    runner = Runner(out)
    phase = 'inputs'
    try:
        before = inputs()
        external = core is not None
        if not external:
            phase = 'build'
            core = out/'core'
            pins['core'] = prepare(core,compilers)
            print('core receipt',pins['core'],flush=True)
        phase = 'checks'
        result = summarize(out,core,pins,browser,reference,runner)
        require(inputs()==before,'sources changed during CI')
        phase = 'report'
        for name,raw in reports(result).items():
            io.save(out/name,raw)
        require(inputs()==before,'sources changed during CI')
        return seal(out,dict(kind=KIND,inputs=before,pins=pins,external_core=external,
                             paired=reference is not None))
    except BaseException as error:
        failure = dict(phase=phase,status='failed',error=type(error).__name__,reason=str(error),
                       pins=pins,release_authorized=False)
        io.save(out/'failure.json',io.encode(failure))
        raise


def verify(out,pin,core,browser,reference):
    receipt = validate(out,pin,KIND)
    pins = receipt['pins']
    require((core is not None)==receipt['external_core'] and (browser is not None)==('browser' in pins)
            and (reference is not None)==receipt['paired'],'supply the original external input paths')
    require(inputs()==receipt['inputs'],'CI sources changed')
    result = summarize(out,core or out/'core',pins,browser,reference)
    for name,raw in reports(result).items():
        require(io.read(out/name)==raw,'could not reconstruct '+name)
    validate(out,pin,KIND)
    require(inputs()==receipt['inputs'],'sources changed during review')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action',required=True)
    for mode in ('run','verify'):
        sub = actions.add_parser(mode)
        sub.add_argument('output',type=Path)
        sub.add_argument('--core',type=Path,help='reuse a separately pinned build')
        sub.add_argument('--browser',type=Path,help='check an earlier private browser stage')
        sub.add_argument('--reference',type=Path,help='original paired warm-up directory')
        if mode=='run':
            sub.add_argument('--core-pin')
            sub.add_argument('--browser-pin')
            sub.add_argument('--compilers',nargs=2)
        else:
            sub.add_argument('--pin',required=True)
    args = parser.parse_args()
    require(__debug__,'assertions must be enabled')
    out,core,browser,reference = [direct(p) if p else None for p in
                                 (args.output,args.core,args.browser,args.reference)]
    require(not reference or browser,'reference requires browser evidence')
    if args.action=='verify':
        verify(out,args.pin,core,browser,reference)
        print('Verified private CI evidence',args.pin)
        return
    require(not (core and args.compilers),'cannot change compilers for a stored build')
    pins = {}
    for name,path,pin in [('core',core,args.core_pin),('browser',browser,args.browser_pin)]:
        require(bool(path)==bool(pin),name+' needs both path and pin')
        if path:
            pins[name]=pin
    gcc = next((f'g++-{v}' for v in range(18,11,-1) if shutil.which(f'g++-{v}')),'g++')
    print(run(out,core,pins,browser,reference,args.compilers or ['clang++',gcc]),flush=True)


if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,OSError) as error:
        sys.exit('private CI stopped: '+str(error))
