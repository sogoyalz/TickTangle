import server as s,monitor,json,sys
args=dict(day='08',symbols=['AAPL','MSFT','NVDA'],begin=57300,length=30)
data,hit=monitor.measure(s.response,args)
assert not hit
again,hit=monitor.measure(s.response,args)
assert hit and data==again
result=s.performance(dict(op='read'))
assert result['reader']>0 and result['server']>0 and result['pages']==1
print(json.dumps(result,indent=2))
