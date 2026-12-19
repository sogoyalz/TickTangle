"""Small deterministic SVG exhibits. Data labels come from validated study days."""
import csv
from math import ceil, log10
from xml.sax.saxutils import escape


def svg(path, title, description, height, lines):
    with path.open("x",encoding="utf-8") as out:
        print(f'<svg xmlns="http://www.w3.org/2000/svg" width="940" height="{height}" '
              f'viewBox="0 0 940 {height}" role="img" font-family="sans-serif" font-size="14" fill="#182e3c">',file=out)
        print(f'<title>{escape(title)}</title><desc>{escape(description)}</desc>',file=out)
        print('<rect width="100%" height="100%" fill="#f7f9fb"/>',file=out)
        print(f'<text x="30" y="38" font-size="21" font-weight="bold">{escape(title)}</text>',file=out)
        print(f'<text x="30" y="65">{escape(description)}</text>',file=out)
        print(*lines,sep="\n",file=out)
        print("</svg>",file=out)


def effects(folder, label, primary):
    values = [(day,r["total"]["net_per_10000"]) for day,r in primary["days"].items()]
    values.append(("Equal-day mean",primary["summary"]["equal_day_per_10000"]))
    limit = max(1,*(abs(v) for _,v in values))
    lines = ['<path d="M490 93V272" stroke="#5d7484"/>',
             '<text x="490" y="88" text-anchor="middle">0</text>',
             '<text x="210" y="299">← More harms</text>',
             '<text x="770" y="299" text-anchor="end">More rescues →</text>']
    for i,(day,v) in enumerate(values):
        y = 116+43*i
        x = 490+280*v/limit
        color = "#006962" if v >= 0 else "#a23820"
        if i==3:
            lines.append('<path d="M30 224H910" stroke="#a8b5bc"/>')
        lines.extend([f'<text x="30" y="{y+5}">{day}</text>',
                      f'<path d="M208 {y}H772" stroke="#d9e2e7"/>',
                      f'<path d="M490 {y}H{x:.3f}" stroke="{color}" stroke-width="3"/>',
                      f'<circle cx="{x:.3f}" cy="{y}" r="6" fill="{color}"/>',
                      f'<text x="910" y="{y+5}" text-anchor="end" font-weight="bold">{v:+.6g}</text>'])
    svg(folder/"paired.svg",label+" · paired daily differences",
        "Rescues minus harms per 10,000 eligible versions. Two workers, 300 ns per job.",322,lines)


def lifetimes(folder, label, dates):
    path = folder/"lifetimes.csv"
    with path.open(newline="") as f:
        decades = max(1,ceil(log10(max(int(r["lifetime_ns"]) for r in csv.DictReader(f)))))
    # Cap display memory even for a session with millions of distinct lifetimes.
    # Collapse values only within a tenth of a display pixel. CSV is exact.
    steps = {d:{} for d in dates}
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            x = round(7100*log10(int(row["lifetime_ns"]))/decades)
            steps[row["day"]][x] = int(row["cumulative"])/int(row["eligible"])
    lines = []
    for i,(date,points) in enumerate(steps.items()):
        y = 200+i*146
        lines.append(f'<text x="30" y="{y-48}" font-weight="bold">{date}</text>')
        for pct in (0,50,100):
            lines.extend([f'<text x="166" y="{y-pct+4}" text-anchor="end" font-size="12">{pct}%</text>',
                          f'<path d="M180 {y-pct}H890" stroke="#d4dfe5"/>'])
        curve = [f"M180 {y}"]+[f"H{180+x/10:.1f}V{y-100*share:.4f}" for x,share in sorted(points.items())]
        lines.append(f'<path d="{"".join(curve)}H890" fill="none" stroke="#006962" stroke-width="2.6"/>')
    for k in range(decades+1):
        x = 180+710*k/decades
        lines.append(f'<text x="{x:.2f}" y="520" text-anchor="middle">{"1" if k==0 else f"1e{k}"}</text>')
    lines.append('<text x="535" y="550" text-anchor="middle">Lifetime in ns · logarithmic scale</text>')
    svg(folder/"lifetimes.svg",label+" · price-version lifetimes",
        "Cumulative fraction with a lifetime at or below each duration. Censored versions are excluded.",572,lines)
