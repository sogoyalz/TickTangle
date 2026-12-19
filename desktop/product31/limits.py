import server as s,os,base64
from unittest.mock import patch
args=dict(day='08',begin=34260,length=30,symbols=['NVDA'])
with patch.object(s,'process',return_value={'ok':True}):
 for i in range(14):s.response('window',dict(args,begin=34260+i))
 assert len(s.cache)==12 and not s.response('window',args)[1]
payload=base64.b64encode(os.urandom(1024*1024)).decode()
with patch.object(s,'process',return_value={'raw':payload*2}):
 for i in range(10):s.response('window',dict(args,begin=35000+i))
 assert 0<len(s.cache)<10 and sum(map(len,s.cache.values()))<=16*1024**2
with patch.object(s,'process',return_value={'raw':payload*17}):
 for _ in range(2):assert not s.response('window',dict(args,begin=36000))[1]
assert not s.waiting
print('Count, compressed capacity, oversized reply bypass passed')
