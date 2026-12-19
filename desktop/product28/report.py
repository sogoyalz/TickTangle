from check import *
import base64,sys
sys.path.insert(0,str(o.parents[1]/'website'))
from bundle import publish
training()
verify(o)
ledger,m=verify(o/'paired')
maps={s:[int(a),int(b)] for s,a,b in (line.split() for line in (o/'paired/maps.tsv').read_text().splitlines())}
records=[]
with (o/'forecast.csv').open() as f:
 for line in list(csv.reader(f))[1:]:
  s,estimate,n,error=line
  check(s[0].isalnum() and float(error)==int(n)-float(estimate))
  counts=ledger.get(s)
  check(counts is not None or not int(n))
  owners=maps.get(s,[None,None])
  records.append([s,*owners,float(estimate),int(n),int(n)-float(estimate),*(counts or [None]*6)])
check(len(set(r[0] for r in records))==len(records)==len(maps.keys()|ledger.keys()))
check(sum(r[4] for r in records)==m['jobs'])
data=dict(records=records,metrics=m,forecast=json.loads((o/'forecast.json').read_text()),training=json.loads((o/'training.json').read_text()))
js='const study='+json.dumps(data,separators=(',',':'))+';\n'+(o/'app.js').read_text()
check('</script' not in js.lower())
pin=base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
publish(o/'placement.html',(o/'template.html').read_text().replace('PIN_VALUE',pin).replace('SCRIPT_BODY',js))
html=(o.parent/'product27/compare.html').read_text()
check(html.count('<nav>')==1)
publish(o/'compare.html',html.replace('<nav>','<nav><a href="placement.html">Placement review</a>'))
