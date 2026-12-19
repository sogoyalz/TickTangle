"""Deterministic tables and signed bar plots from validated paired ledgers."""
import csv
from html import escape


def plot(path, title, rows):
    if not rows:
        return
    scale = 245/max([abs(v) for _, v in rows]+[1e-12])
    height = 70+26*len(rows)
    with path.open("x") as file:
        print(f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" font-family="sans-serif" font-size="14">', file=file)
        print('<rect width="100%" height="100%" fill="white"/>', file=file)
        print(f'<text x="16" y="27" font-size="18">{escape(title)}</text>', file=file)
        print(f'<path d="M555 40 V{height-10}" stroke="#888"/>', file=file)
        for i,(label, value) in enumerate(rows):
            y = 58+i*26
            x = 555+min(0,value*scale)
            color = "#167769" if value >= 0 else "#b34331"
            print(f'<text x="16" y="{y}">{escape(label)}</text>'
                  f'<rect x="{x:.3f}" y="{y-13}" width="{abs(value*scale):.3f}" height="15" fill="{color}"/>'
                  f'<text x="817" y="{y}">{value:.6g}</text>', file=file)
        print("</svg>", file=file)


def render(report, scope, folder):
    folder.mkdir(mode=0o700)
    title = "Synthetic FIFO" if scope == "synthetic" else "Historical Nasdaq FIFO model"
    with (folder/"daily.csv").open("x", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["scope","workers/ns","date","status","reason","N","censored","intrinsic","hash_P","cpu_P",
                         "rescues","harms","net_per_10000"])
        for setting, data in report.items():
            for day, row in data["days"].items():
                writer.writerow([scope,setting,day,row["status"],row.get("reason",""),
                                 *(row.get("total",{}).get(k) for k in ("eligible","censored","intrinsic","hash_p",
                                                                      "cpu_p","rescues","harms","net_per_10000"))])
    for name, axis in (("cost",0),("workers",1)):
        rows = [(k, r["summary"]["equal_day_per_10000"]) for k,r in report.items()
                if r["summary"] and k.split("/")[axis] == ("2" if axis == 0 else "300")]
        plot(folder/(name+".svg"),title+" · equal-day net per 10,000 · workers/ns", rows)
    primary = report["2/300"]
    days = [(d,v["total"]) for d,v in primary["days"].items() if v["status"] == "valid"]
    for name, fields in (("effects",["net_per_10000"]),("transitions",["rescues","harms"]),
                         ("placement",["hash_p","cpu_p","intrinsic"])):
        plot(folder/(name+".svg"), title+" · "+name+" · 2 workers, 300 ns",
             [(d+" "+key, r[key]) for d,r in days for key in fields])
    if primary["summary"]:
        stocks = primary["summary"]["symbols"]
        ranked = sorted(stocks, key=lambda s: (-(stocks[s]["rescues"]+stocks[s]["harms"]),s))
        plot(folder/"concentration.svg", title+" · rescues + harms · top 20 by count",
             [(s,stocks[s]["rescues"]+stocks[s]["harms"]) for s in ranked[:20]])
