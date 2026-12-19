import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import storage_plan as plan


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.a,self.b=plan.study.DEV[:2]
        self.rows = {self.a:dict(receipt_bytes=10,database_bytes=2,native_scratch_bytes=1),
                     self.b:dict(receipt_bytes=5,database_bytes=8,native_scratch_bytes=3)}
        self.volumes = [dict(roles=["output"],free_bytes=12807),
                        dict(roles=["python","native","sqlite_hint"],free_bytes=216)]

    def test_component_maxima_and_limit(self):
        result = plan.estimate(self.rows,self.volumes,2,7,10)
        self.assertEqual(result["component_maxima"]["receipt_bytes"]["days"],[self.a])
        self.assertEqual(result["component_maxima"]["database_bytes"]["days"],[self.b])
        self.assertEqual(result["whole_multiples_after_reserve"],9)
        self.assertEqual(result["limiting_role_groups"],[["python","native","sqlite_hint"]])
        self.assertEqual(result["unsampled_development_days"],plan.study.DEV[2:])
        self.assertEqual([r["budget_bytes"] for r in result["scenario"]["volumes"]],[12807,217])
        self.assertTrue(result["scenario"]["any_deficit"])
        self.volumes[1]["free_bytes"]+=1
        exact = plan.estimate(self.rows,self.volumes,2,7,10)
        self.assertEqual(exact["whole_multiples_after_reserve"],10)
        self.assertEqual(len(exact["limiting_role_groups"]),2)
        self.assertFalse(exact["scenario"]["any_deficit"])

    def test_reserve_and_unknowns(self):
        result=plan.estimate(self.rows,self.volumes,2,217,1)
        self.assertEqual(result["whole_multiples_after_reserve"],0)
        self.assertTrue(result["scenario"]["any_deficit"])
        for rows in ({},{plan.study.TEST[0]:self.rows[self.a]},{self.a:dict(self.rows[self.a],receipt_bytes=True)}):
            with self.assertRaises(ValueError):
                plan.estimate(rows,self.volumes,2,7,1)

    def test_retained_failures(self):
        with tempfile.TemporaryDirectory() as name:
            base=Path(name)
            one=(self.a,base/"missing","0"*64)
            for i,entries in enumerate(([one,one],[(plan.study.TEST[0],base,"0"*64)],[])):
                with patch.object(plan.sizing,"check_folder",side_effect=AssertionError("read before validation")) as opened:
                    result=plan.plan(base/str(i),None,None,entries,1,0,2)
                opened.assert_not_called()
                self.assertEqual(result["status"],"invalid")
            result=plan.plan(base/"failed",None,None,[one,(self.b,base/"other","1"*64)],1,0,2)
            self.assertEqual(result["status"],"infrastructure_failure")
            self.assertNotIn("projection",result)
            self.assertEqual(len(result["attempts"]),2)
            self.assertEqual(json.loads((base/"failed/storage.json").read_bytes()),result)
            with self.assertRaises(FileExistsError):
                plan.plan(base/"failed",None,None,[],1,0,2)
