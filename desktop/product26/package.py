from indexed import *
import sys
site=root.parents[1]/'website'
sys.path.insert(0,str(site))
from bundle import bundle,publish
def pin(s):
 return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
def replace_script(html,old,new):
 check(html.count('<script>'+old+'</script>')==1 and html.count(pin(old))==1 and '</script' not in new.lower())
 return html.replace('<script>'+old+'</script>','<script>'+new+'</script>').replace(pin(old),pin(new))
def replay(dates):
 html=bundle()
 app=(site/'app.js').read_text()
 marker='sample(TICK_SAMPLES[0]);'
 check(app.count(marker)==1)
 panel=(root/'panel.js').read_text().replace('INDEX_DATES',json.dumps(dates))
 html=replace_script(html,app,app.replace(marker,marker+'\n'+panel))
 html=html.replace("connect-src 'none'","connect-src 'self'")
 return html.replace('<main class="wrap">','<main class="wrap">'+(root/'panel.html').read_text()).replace('</style>',(root/'panel.css').read_text()+'</style>')
def explorer():
 html=(prior/'TickTangle/index.html').read_text()
 original=html.split('<script>',1)[1].split('</script>',1)[0]
 marker='function link(){'
 check(original.count(marker)==1)
 extra="""
 const dest='replay.html?'+new URLSearchParams({day:active,symbol:chosen||'AAPL',minute,load:'1'});
 $('indexed').href=dest;
 $('indexed').textContent='Replay '+(chosen||'AAPL')+' at '+clock(minute)+' →';
 $('indexed').hidden=!!chosen&&!values[active];
 """
 html=replace_script(html,original,original.replace(marker,marker+extra).replace('Prices and replay cover AAPL, MSFT and NVDA only.','These preset recordings cover AAPL, MSFT and NVDA. Use Replay above for any listed symbol.'))
 return html.replace('<button id="save">','<a id="indexed">Indexed replay</a><button id="save">').replace('Price &amp; order-book replay','Three-instrument recordings')
if __name__=='__main__':
 publish(root/'replay.html',replay(list(rows)))
 publish(root/'index.html',explorer())
 for path in ('index.html','replay.html'):
  html=(root/path).read_text()
  for item in html.split('<script>')[1:]:check(pin(item.split('</script>')[0]) in html)
