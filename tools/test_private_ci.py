"""Negative controls for the local synthetic CI receipt and its input ledgers."""
import itertools
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import ci_evidence as ev
import offline_review as io
import private_ci as ci


class PrivateCI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_exact_ctest_inventory(self):
        config = 'add_test("alpha" "x")\nadd_test("beta" "y")'
        log = (' 1/2 Test #1: alpha .... Passed  0.11 sec\n'
               ' 2/2 Test #2: beta ..... Passed  0.02 sec\n'
               '100% tests passed, 0 tests failed out of 2\n')
        self.assertEqual(ev.ctest_results(config,log),['alpha','beta'])
        for bad in (log.replace('beta','alpha'),log.replace('#1','#2'),log.replace('Passed','Skipped'),
                    log.replace('out of 2','out of 3'),log.split('\n',1)[1],log+log):
            with self.assertRaises(ValueError):
                ev.ctest_results(config,bad)
        with self.assertRaises(ValueError):
            ev.ctest_results('',log)

    def test_nonempty_unittest(self):
        log = b'Ran 2 tests in 1s\n\nOK\n'
        self.assertEqual(ev.tests_passed(log),2)
        for bad in (log.replace(b'2',b'0'),log+b'failed\n',log+log,log.replace(b'OK',b'OK (skipped=1)')):
            with self.assertRaises(ValueError):
                ev.tests_passed(bad)

    def test_changed_command_and_output(self):
        cmds = {'check':['node','script']}
        log = self.root/'check.log'
        log.write_bytes(b'pass')
        path = self.root/'check.jsonl'
        start = dict(step='check',command=cmds['check'],overrides={})
        end = dict(status='complete',exit=0,sha256=io.sha(b'pass'))
        good = json.dumps(start)+'\n'+json.dumps(end)+'\n'
        path.write_text(good)
        self.assertEqual(ev.completed(self.root,cmds),['check'])
        for bad in (good[:-1],good.replace('script','other'),good.replace('complete','failed'),good+good):
            path.write_text(bad)
            with self.assertRaises(ValueError):
                ev.completed(self.root,cmds)
        path.write_text(good)
        log.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            ev.completed(self.root,cmds)

    def test_export_count_excludes_header_and_terminal_newline(self):
        script = """
            const {describe}=require('./tools/timeline_matrix.cjs');
            const assert=require('node:assert/strict');
            const input=process.argv[1];
            assert.throws(()=>describe(input.trimEnd()));
            assert.throws(()=>describe(input+'\\n'));
            console.log(JSON.stringify(describe(input)));
        """
        raw = 'header\nfirst\nsecond\n'
        actual = subprocess.check_output(['node','-e',script,raw],cwd=ci.ROOT)
        self.assertEqual(json.loads(actual),[2,io.sha(raw.encode())])

    def test_timeline_order_and_completion(self):
        cases = itertools.product(('aligned','staggered','edge'),range(2),range(11),(-1,0,1))
        lines = [json.dumps([1,*args,1,io.sha(b'header\nrow\n')]) for args in cases]
        with patch.object(ev.check_boundary_csv,'reconstruct',return_value=b'header\nrow\n'):
            def check(records):
                return ev.timeline_results({'runs':[{}]},'\n'.join(records).encode())
            self.assertEqual(check(lines),dict(exports=198,rows=198))
            for bad in (lines[:-1],lines+lines[:1],lines[::-1],[lines[1],*lines[1:]]):
                with self.assertRaises(ValueError):
                    check(bad)

    def test_hardware_boundaries(self):
        cell = dict(lag_budget_ns=25000,worst_lag_ns=24999,change_vs_off={'1':-.05,'16':.05})
        self.assertEqual(ev.failures(cell),[])
        self.assertEqual(ev.failures(dict(cell,worst_lag_ns=25000)),['producer lag'])
        self.assertEqual(ev.failures(dict(cell,change_vs_off={'1':-.05001,'16':.051})),
                         ['sampled overhead','full overhead'])
        with self.assertRaises(ValueError):
            ev.failures(dict(cell,change_vs_off={'1':float('nan'),'16':0}))

    def test_software_success_keeps_failed_hardware_visible(self):
        keys = itertools.product(('aligned','staggered'),('baseline','repeat'),range(2),range(2))
        rows = [dict(schedule=s,launch=l,arm=a,null=n,gate=dict(qualified=False,reason='incomplete trial'),
                     reasons=['incomplete trial'])
                for s,l,a,n in keys]
        review = dict(scope='synthetic_repeat',transfer_qualified=False,rows=rows)
        self.assertEqual(ev.hardware_results(review)['failed'],16)
        for changed in (rows[:-1],rows+[rows[0]],[dict(rows[0],reasons=[]),*rows[1:]]):
            with self.assertRaises(ValueError):
                ev.hardware_results(dict(review,rows=changed))

    def test_failure_cannot_be_resumed_as_success(self):
        out = self.root/'result'
        with patch.object(ci,'prepare',side_effect=ValueError('stopped')):
            with self.assertRaisesRegex(ValueError,'stopped'):
                ci.run(out,None,{},None,None,[])
        self.assertFalse((out/'receipt.json').exists())
        self.assertEqual(json.loads((out/'failure.json').read_bytes())['phase'],'build')
        with self.assertRaises(FileExistsError):
            ci.run(out,None,{},None,None,[])

    def test_reconstruct_report_and_reject_substitution(self):
        sample = dict(builds=[dict(compiler='GNU',version='test',ctest=['a'],suites={'tools':1})],
                      matching_files=1,tool_tests=2,product=None)
        out = self.root/'ci'
        with patch.object(ci,'prepare',return_value='a'*64),patch.object(ci,'summarize',return_value=sample):
            pin = ci.run(out,None,{},None,None,[])
            ci.verify(out,pin,None,None,None)
            xml = ET.parse(out/'junit.xml').getroot()
            self.assertEqual(int(xml.attrib['tests']),len(xml))
            with self.assertRaises(ValueError):
                ci.verify(out,pin,self.root,None,None)
            (out/'REPORT.md').write_text('changed')
            with self.assertRaises(ValueError):
                ci.verify(out,pin,None,None,None)
