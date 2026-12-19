import hashlib,base64,os,sys
from pathlib import Path
os.umask(0o077)
o=Path(__file__).resolve().parent
sys.path.insert(0,str(o.parents[1]/'website'))
from bundle import publish
def pin(s):return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
def read(f):return (o/f).read_text()
shared=read('shared.js')
code=shared+read('home.js')
publish(o/'home.html',read('home.html.in').replace('PIN',pin(code)).replace('CODE',code))
bar='<div style="display:flex;flex-wrap:wrap;gap:12px;align-items:center;padding:12px"><a style="color:#beaaff" href="home.html">← Workspaces</a><button id="wsSave">Save view</button><span role="status" id="wsMessage"></span></div>'
for kind,phase in [('replay',27),('compare',28),('placement',28),('index',27)]:
 html=read(f'../product{phase}/{kind}.html')
 if kind=='index':
  publish(o/'index.html',html.replace('<header>','<a href="home.html">Workspaces</a><header>'))
  continue
 old=html.rsplit('<script>',1)[1].split('</script>',1)[0]
 js=old
 if kind=='compare':
  js=js.replace('let pair,','let savedRange,resuming;let pair,').replace('  render(begin);',"""  savedRange={start,length};
  render(resuming??begin);resuming=null;
  rememberWorkspace(getView());""",1).replace(' finally{if(request===ctl)', ' finally{if(request===ctl)resuming=null;if(request===ctl)')
  js=js.replace('const dates=', 'const dates=')
  js=js[:js.rindex('})();')]+"""
function getView(){return pair?{kind:'compare',days:pair.map(x=>x.day),symbols:pair.map(x=>x.symbol),...savedRange,at:now,after:0,focus:''}:null}
saveBar(()=>{pause();return getView()});
restoreView('compare').then(v=>{
 if(!v)return;
 for(const [i,k] of ['A','B'].entries()){$('day'+k).value=v.days[i];$('sym'+k).value=v.symbols[i]}
 $('time').value=fmt(v.start*ns).slice(0,8);$('length').value=v.length;
 resuming=v.at;$('pair').requestSubmit();
}).catch(wsError);
})();
"""
 elif kind=='replay':
  js=js.replace(' let request=null,lookup=null,continuation=null;', ' let savedWindow,restore;let request=null,lookup=null,continuation=null;')
  js=js.replace('     seek(events[0].t,1);',"""     savedWindow={session:data,config:{kind:'replay',days:[day],symbols:names,start:begin,length,after}};
     const jumpTo=restore?.at??1;
     symbol=restore?.focus??first;$('instrument').value=symbol;
     restore=null;seek(events[jumpTo-1].t,jumpTo);
     rememberWorkspace(snapshotView());""")
  js=js.replace(" if(params.get('load')==='1')replay();",""" function snapshotView(){return savedWindow?.session===data?{...savedWindow.config,focus:symbol,at:pos}:null}
 saveBar(()=>{pause();return snapshotView()});
 restoreView('replay').then(v=>{
  if(!v){if(params.get('load')==='1')replay();return}
  options.value=v.days[0];ticker.value=v.symbols[0];$('ixOthers').value=v.symbols.slice(1).join(',');
  setClock(v.start);duration.value=v.length;update();suggest();
  restore=v;replay(v.after);
 }).catch(wsError);""")
  js=js.replace('   cancel();pause();','   const resume=restore;restore=null;cancel();pause();').replace('restore?.at','resume?.at').replace('restore?.focus','resume?.focus')
 else:
  bar+='<label><input type="checkbox" id="compact"> Hide training details</label>'
  js+="""
const details=document.querySelectorAll('section')[1];
$('compact').onchange=()=>details.hidden=$('compact').checked;
$('search').maxLength=16;
saveBar(()=>({kind:'placement',filter:$('filter').selectedIndex,sort:$('sort').selectedIndex,search:$('search').value,compact:$('compact').checked}));
restoreView('placement').then(v=>{
 if(!v)return;
 $('filter').selectedIndex=v.filter;$('sort').selectedIndex=v.sort;$('search').value=v.search;$('compact').checked=v.compact;
 $('compact').onchange();render();
}).catch(wsError);
"""
 js=shared+js
 assert js!=old and '</script' not in js.lower() and pin(old) in html
 html=html.replace('<script>'+old+'</script>','<script>'+js+'</script>').replace(pin(old),pin(js))
 if "connect-src 'self'" not in html:html=html.replace("default-src 'none';","default-src 'none'; connect-src 'self';")
 html=html.replace('<body>','<body>'+bar,1)
 assert 'id="wsSave"' in html
 publish(o/(kind+'.html'),html)
