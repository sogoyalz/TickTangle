import index
from common import *
index.rows={k:rows[k] for k in ['08','09']}
index.publish=lambda _,content:publish(root/'two-days-test.html',content)
index.build()
