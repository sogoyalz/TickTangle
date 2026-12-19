from unittest.mock import patch
import verify_release as v
import json
v.verify()
real=v.digest
def rejected():
 try:v.verify()
 except ValueError:return
 raise AssertionError('Invalid release accepted')
with patch.object(v.Path,'read_text',return_value='{}'):rejected()
with patch.object(v,'digest',side_effect=lambda p:'0'*64 if p.name=='query' else real(p)):rejected()
with patch.object(v,'digest',side_effect=lambda p:'0'*64 if p.name=='catalog.json' else real(p)):rejected()
print('Valid installation passed. Incomplete inventory, changed engine and mismatched catalog refused.')
