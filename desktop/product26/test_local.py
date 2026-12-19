import http.client,threading,json
from server import make
with make() as s:
 assert s.server_address[0]=='127.0.0.1'
 t=threading.Thread(target=s.serve_forever,daemon=True)
 t.start()
 try:
  def check(method,key,expected,host=s.host,origin='http://'+s.host,body=None):
   c=http.client.HTTPConnection(s.host,timeout=15)
   c.request(method,key,body,{'Host':host,'Origin':origin,'Content-Type':'application/json'})
   r=c.getresponse()
   assert r.status==expected,(key,r.status)
   assert r.getheader('Cache-Control')=='no-store'
   data=r.read()
   c.close()
   return data
  check('GET','/',404)
  check('GET',s.prefix+'09/blocks.bin',404)
  check('GET',s.prefix+'replay.html',404,host='invalid.example')
  check('POST',s.prefix+'window',403,origin='https://invalid.example')
  check('POST',s.prefix+'lookup',400,body='x'*513)
  for d in ('08','09','10','11','12','16','17','18'):
   result=json.loads(check('POST',s.prefix+'lookup',200,body=json.dumps(dict(day=d,symbol='AAPL'))))
   assert result['total']>0 and 'AAPL' in result['matches']
  print('Loopback routing, file restrictions, origin, request size, no-store and eight directory checks passed.')
 finally:s.shutdown();t.join()
