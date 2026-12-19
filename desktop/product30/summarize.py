import csv,statistics
for file in ['results.csv','warm.csv']:
 rows=list(csv.DictReader(open(file)))
 assert len(rows)==(10 if file=='results.csv' else 8)
 for name in ['TSLA','AAPL+MSFT+NVDA']:
  subset=[r for r in rows if r['tickers']==name]
  print(file,name,*[round(statistics.median(float(r[k]) for r in subset),2) for k in ('reference_ms','parallel_ms','cached_ms')],round(100*sum(int(r['packed']) for r in subset)/sum(int(r['bytes']) for r in subset),1))
