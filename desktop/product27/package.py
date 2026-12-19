from pathlib import Path
import hashlib,base64,sys
base=Path(__file__).resolve().parent
site=base.parents[1]/'website'
sys.path.insert(0,str(site))
from bundle import publish
def pin(text):return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
js=(site/'engine.js').read_text()+'\n'+(base/'compare.js').read_text()
assert '</script' not in js.lower()
publish(base/'compare.html',(base/'template.html').read_text().replace('PIN_VALUE',pin(js)).replace('SCRIPT_BODY',js))
for name,marker in [('index.html','<a id="indexed"'),('replay.html','<a href="index.html" id="ixBack"')]:
 html=(base.parent/'product26'/name).read_text()
 assert html.count(marker)==1
 html=html.replace(marker,'<a href="compare.html" style="color:white;background:#6246c9;border-radius:8px;padding:10px 12px;text-decoration:none">Compare books</a>'+marker)
 for part in html.split('<script>')[1:]:assert pin(part.split('</script>')[0]) in html
 publish(base/name,html)
