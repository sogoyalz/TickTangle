from verify_release import *
(base/'release.json').write_text(json.dumps({n:digest(base/n) for n in files},indent=2))
