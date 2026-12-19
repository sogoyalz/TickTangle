def check(condition):
    if not condition:
        raise ValueError("unreconciled comparison")


def reconcile(data, path):
    fields = "frames jobs fallback hash0 hash1 cpu0 cpu1 versions censored eligible intrinsic hash cpu rescues harms both".split()
    check(len(data.splitlines()) == len(fields))
    r = {k: int(v) for k, v in (line.split() for line in data.decode().splitlines())}
    check(set(r) == set(fields) and r["jobs"] <= r["frames"])
    check(
        min(r.values()) >= 0
        and r["jobs"] == r["hash0"] + r["hash1"] == r["cpu0"] + r["cpu1"]
    )
    check(r["eligible"] > 0 and r["versions"] == r["eligible"] + r["censored"])
    check(r["hash"] == r["rescues"] + r["both"] and r["cpu"] == r["harms"] + r["both"])
    rows = {}
    for line in path.read_text().splitlines():
        k, *values = line.split("\t")
        check(k and k not in rows)
        n, i, x, y, b, z = map(int, values)
        check(min(n, i, x, y, b, z) >= 0 and b <= min(x, y) and i + x + y - b <= n)
        rows[k] = (n, i, x, y, b, z)
    check(
        list(map(sum, zip(*rows.values())))
        == [r[k] for k in ("eligible", "intrinsic", "hash", "cpu", "both", "censored")]
    )
    return r, rows
