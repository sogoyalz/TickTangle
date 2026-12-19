"""Exercise timed paths without making host-dependent speed assertions."""
from itertools import product
import json
import sys
import subprocess
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"python/analysis"))
import native_experiment as native
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"pilot"))
import clock_review


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("malformed timings accepted")


def small():
    jobs = [(1,1,native.BEGIN), (2,2,native.BEGIN)]
    labels = {1:native.BEGIN+4, 2:native.BEGIN+9}
    header = f"trial,0,0,0,1,0,1,ok,1,2,2,2,2,9,2,0,{native.BEGIN},".split(",")
    first = "probe,0,1,0,0,0,0,0,4".split(",")
    last = "probe,1,2,0,0,0,1,4,8".split(",")
    valid = native.trial(header, iter([first,last]), jobs, labels, 0)
    assert valid["model_expired"] == 2 and valid["median_finish_minus_model_ns"] == -444
    assert valid["expired_ids"] == [1] and valid["near_deadline"] == 1
    for rows in ([first], [last,first], [first,first], [first,last[:7]+["3","8"]],
                 [first,last[:7]+["4","10"]], [first,last[:3]+["1"]+last[4:]]):
        reject(native.trial, header, iter(rows), jobs, labels, 0)
    a, b = dict(valid, pair=1), dict(valid, pair=1, arm=1, expired_ids=[2])
    assert native.paired_diagnostics([a,b],1,labels) == [
        dict(pair=1,exposure=2,rescues=1,harms=1,both_expired=0,both_timely=0,net=0,model_net=0,lag_change_ns=0)]
    reject(native.paired_diagnostics,[a,dict(b,expired_ids=[3])],1,labels)
    assert "invalid" in native.paired_diagnostics([a,dict(b,status="ring_full")],1,labels)[0]


def bounds():
    left = {1:-1,2:1,3:0}
    right = {1:0,2:-2,3:1}
    result = clock_review.transitions(left,right,1)
    assert result["near_a"]==3 and result["near_b"]==2 and result["ambiguous_either"]==2
    # Enumerate all 729 signed perturbations. At the upper endpoint equality
    # is still an expiration, even though the timer is within the band.
    def outcome(errors):
        a,b = [{k for k,v in margins.items() if v+errors[offset+k-1]>=0}
               for margins,offset in ((left,0),(right,3))]
        return dict(rescues=len(a-b),harms=len(b-a),net=len(a)-len(b),expired_a=len(a),expired_b=len(b))
    rows = [outcome(e) for e in product((-1,0,1),repeat=6)]
    for key,observed in outcome([0]*6).items():
        values = [row[key] for row in rows]
        assert result[key]==[min(values),observed,max(values)]
        assert clock_review.transitions(left,right,0)[key]==[observed]*3
    reject(clock_review.transitions,left,{1:0},1)
    reject(clock_review.transitions,left,right,-1)
    reject(clock_review.transitions,left,right,True)


bounds()
small()
with tempfile.TemporaryDirectory() as tmp:
    report = native.run(Path(sys.argv[1]), Path(tmp)/"trial", 2, False)
    root = Path(tmp)/"trial"
    exe = Path(sys.argv[1])/"native_probe_matrix"
    for args,reason in [(("0","64",""),"invalid trial size"),(("2","0","01"),"invalid trial size"),
                        (("2","4x","01"),"invalid trial size"),(("3","64","001"),"even pairs"),
                        (("102","64","01"),"even pairs"),(("2","64","11"),"unbalanced"),
                        (("2","64","0x"),"unbalanced"),(("2","64","0"),"unbalanced")]:
        failed = subprocess.run([exe,root/"synthetic.gz",*args],text=True,capture_output=True,timeout=30)
        assert failed.returncode==1 and not failed.stdout and reason in failed.stderr
    path = root/"report.json"
    pin = native.sha(path)
    reviewed = clock_review.review(root,pin)
    assert reviewed["trials"]==72 and len(reviewed["comparisons"])==2
    for pair,observed in zip(reviewed["comparisons"],report["exploratory_pairs"]):
        assert pair["eligible"]==256
        for key in ("rescues","harms","net"):
            assert pair[key][1]==observed[key]
    reject(clock_review.review,root,"0"*64)
    original = path.read_bytes()
    altered = json.loads(original)
    altered["trials"][0]["completed"]-=1
    path.write_text(json.dumps(altered))
    reject(clock_review.review,root,native.sha(path))
    path.write_bytes(original)
    with (root/"timings.csv").open("a") as f:
        f.write("extra\n")
    reject(clock_review.review,root,pin)
    trials = report["trials"]
    assert len(trials)==72 and len(report["exploratory_pairs"])==2
    for row in trials:
        assert row["matched"] and row["status"]=="ok" and row["completed"]==6048
        if row["stride"]==0:
            assert row["probes"]==0 and row["median_service_ns"] is None
        if row["stride"]==16:
            assert 0 < row["probes"] < 6048
        scored = row["paced"] and not row["null"] and row["stride"]==1
        assert row["eligible"] == (256 if scored else None)
        assert (row["jobs_per_s"] is None) == bool(row["paced"])
    reject(native.summarize,trials[:-1],2)
    reject(native.summarize,trials+[trials[0]],2)
    reject(native.summarize,[trials[1],trials[0]]+trials[2:],2)
    trials[0]["status"]="ring_full"
    assert not all(x["qualified"] for x in native.summarize(trials,2).values())

    # Both warm-up lengths must retain precisely the same measured jobs.
    command = [exe, root/"synthetic.gz", "2", "8192", "01", "--prefix"]
    lines = iter(subprocess.check_output(command, timeout=60, text=True).splitlines())
    measured = None
    for pair in range(3):
        for lane, position in product(range(2), repeat=2):
            arm = lane ^ (pair % 2)
            length = int(pair == 2) ^ arm ^ position
            assert next(lines) == f"prefix,{length},0,0,0,0"
            trial = next(lines).split(",")
            assert trial[:9] == ["trial",str(pair),str(position),str(arm),"1","0","1","ok","1"]
            warmup = 672*(length+1)
            count = warmup + 5376
            origin = 6000000-2000000*length
            assert list(map(int,trial[9:13])) == [count]*4
            assert list(map(int,trial[14:17])) == [count,warmup,origin]
            jobs = []
            for index in range(count):
                probe = next(lines).split(",")
                assert probe[:2] == ["probe",str(index)] and len(probe) == 9
                if index >= warmup:
                    jobs.append((int(probe[2]), origin+int(probe[4])))
            if measured is None:
                measured = jobs
            assert jobs == measured
    assert next(lines,None) is None
    with open(__file__, "rb") as readonly:
        fail = subprocess.run(command, stdout=readonly, stderr=subprocess.PIPE, timeout=30)
        assert fail.returncode and b"publish complete probe trial" in fail.stderr
