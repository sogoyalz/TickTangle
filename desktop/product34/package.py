from pathlib import Path
import hashlib,base64,re
s=Path('../product29/home.html').read_text()
assert s.count('<script>')==1
s=s.replace('</nav>','</nav>'+Path('panel.html').read_text()).replace('</style>','''
details{background:#141822;border:1px solid #30364a;border-radius:14px;padding:16px}
summary{cursor:pointer;color:#53dcb9;font-weight:600}
#metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
#metrics div{background:#212638;padding:14px;border-radius:9px;font-size:18px;font-variant-numeric:tabular-nums}
#metrics small{display:block;font-size:13px}
</style>''').replace('</script>',Path('panel.js').read_text()+'</script>')
s=s.replace('Private · This Mac','v1.0 · Private · This Mac').replace('<nav>',Path('quick.html').read_text()+'<nav>').replace('</style>',Path('polish.css').read_text()+'</style>').replace('</script>',Path('quick.js').read_text()+'</script>').replace("if(item.name&&!(item.name+' '+detail).toLowerCase().includes(el('find').value.toLowerCase()))","if(item.name&&!(item.name+' '+detail).toLowerCase().includes(el('find').value.trim().toLowerCase()))")
pin=base64.b64encode(hashlib.sha256(s.split('<script>')[1].split('</script>')[0].encode()).digest()).decode()
Path('home.html').write_text(re.sub("sha256-[^']+",'sha256-'+pin,s))
