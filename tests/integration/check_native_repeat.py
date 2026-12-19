"""Check repeat gate thresholds, schedule order and both retained run identities."""
from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"pilot"))
import native_repeat as repeat


def reject(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid comparison accepted")


def boundaries():
    cell = dict(qualified=True,worst_lag_ns=24999,lag_budget_ns=25000,
                change_vs_off={"1":-.05,"16":.05})
    assert repeat.reasons(cell)==[]
    for key,value,reason in (("1",-.050001,"full overhead"),("16",.050001,"sampled overhead")):
        changed = deepcopy(cell)
        changed["change_vs_off"][key] = value
        reject(repeat.reasons,changed)
        changed["qualified"] = False
        assert repeat.reasons(changed)==[reason]
    assert repeat.reasons(dict(cell,worst_lag_ns=25000,qualified=False))==["producer lag"]
    assert repeat.reasons(dict(qualified=False,reason="incomplete trial"))==["incomplete trial"]


def confirm(build,baseline,root,pin,output):
    attempt = repeat.study.load(root/"attempt.json",pin)
    plan = repeat.study.load(root/"plan.json",attempt["plan_sha256"])
    a = repeat.read_run(baseline,plan["baseline_pins"],build)
    b = repeat.read_run(root/"repeat",attempt["pins"],build)
    report = repeat.study.load(output/"review.json")
    assert repeat.compare(a,b)==report["rows"] and not report["transfer_qualified"]
    assert sum(row["trials"] for row in report["rows"])==1056
    assert report["appendix_sha256"]==repeat.study.sha(output/"HARDWARE.md")
    reject(repeat.compare,a,a)
    reject(repeat.read_run,baseline,{"aligned":plan["baseline_pins"]["aligned"]},build)
    reject(repeat.read_run,baseline,attempt["pins"],build)
    for change in ("order","probe","reference","duplicate","missing"):
        bad = deepcopy(b)
        r = bad["staggered"][0]
        if change=="order":
            r["trials"][0],r["trials"][1] = r["trials"][1],r["trials"][0]
        elif change=="probe":
            r["plan"]["probe_strides"] = [0,8,1]
        elif change=="reference":
            r["files"]["reference.tsv"]="0"*64
        elif change=="duplicate":
            r["files"]["timings.csv"]=a["aligned"][0]["files"]["timings.csv"]
        else:
            r["gates"].pop("1/1")
        reject(repeat.compare,a,bad)
    print("Verified all repeat cells, gate boundaries, source identity and schedule challenges")


if __name__=="__main__":
    boundaries()
    confirm(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4],Path(sys.argv[5]))
