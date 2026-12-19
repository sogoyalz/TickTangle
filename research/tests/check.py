import sys
import hashlib
import subprocess
from pathlib import Path

sys.path.insert(0, "tests/integration")
from replay_fixture import fixture, synthetic_gzip, frame

sys.path[:0] = ["research", "python/placement"]
if not __debug__:
    raise RuntimeError("assertions disabled")
mode = sys.argv[1]
o = Path(sys.argv[2])
exe = o / mode
O, C = 34200000000000, 57600000000000
wire = fixture()
frames = []
while wire:
    n = int.from_bytes(wire[:2], "big") + 2
    frames.append(wire[:n])
    wire = wire[n:]
worker = int.from_bytes(hashlib.sha256(b"1729:XNAS:AAPL").digest()[:8], "big") % 2
import struct


def collision(same, deadline, signal_close):
    for i in range(20):
        peer = ("TEST%d" % i).encode()
        if (hashlib.sha256(b"1729:XNAS:" + peer).digest()[7] % 2 == worker) == same:
            break
    else:
        raise AssertionError("missing peer")
    peer = peer.ljust(8, b" ")
    times = [
        0,
        0,
        1,
        O + 100,
        O + 101,
        O + 101,
        O + 102,
        O + 102,
        deadline,
        signal_close,
        C + 100,
    ]
    data = [f[:7] + t.to_bytes(6, "big") + f[13:] for f, t in zip(frames, times)]
    data[3:3] = [
        frame(b"R", 2, 2, peer + bytes(20)),
        frame(b"A", 2, O + 99, struct.pack(">QcI8sI", 10, b"B", 10, peer, 90)),
    ]
    return synthetic_gzip(b"".join(data))


import tempfile

if mode == "train":
    wire = fixture()
    directory = wire[14:55]
    assert directory[2:3] == b"R"

    def run(data, valid=False):
        proc = subprocess.run([exe], input=data, capture_output=True)
        if valid:
            assert proc.returncode == 0 and proc.stdout == b"AAPL\t5\n", proc
        else:
            assert proc.returncode and not proc.stdout, proc

    run(synthetic_gzip(wire), True)
    run(synthetic_gzip(wire[:55] + directory + wire[55:]), True)
    for record in [
        directory[:-1] + b"X",
        directory[:13] + b"B" + directory[14:],
        directory[:3] + b"\0\2" + directory[5:],
    ]:
        run(synthetic_gzip(wire[:55] + record + wire[55:]))
    run(synthetic_gzip(wire)[:-3])
    run(
        synthetic_gzip(
            wire[:55]
            + directory[:7]
            + (10).to_bytes(6, "big")
            + directory[13:]
            + wire[55:]
        )
    )
    print(
        "Passed normal counts, identical repeat, changed metadata, changed symbol, conflicting locate, truncation and clock inversion"
    )

if mode == "extract":
    s = b"AAPL    "
    raw = (
        frame(b"S", 0, 0, b"O")
        + frame(b"R", 1, 0, s + bytes(20))
        + frame(b"S", 0, 1, b"Q")
    )
    idx = 0
    for t, n in [(99999, 333), (100000, 333), (199999, 1), (200000, 334)]:
        for _ in range(n):
            idx += 1
            raw += frame(b"A", 1, t, struct.pack(">QcI8sI", idx, b"B", 10, s, 100))
    raw += frame(b"S", 0, 300000, b"M") + frame(b"S", 0, 400000, b"C")
    assert (
        subprocess.check_output([o / "extract"], input=synthetic_gzip(raw))
        == b"1\tAAPL\t334\n2\tAAPL\t334\nT\tAAPL\t1001\n"
    )
    print("333/334, time edge and final flush passed")

if mode == "grid":
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "map"
        p.write_text(f"AAPL\t{1 - worker} 0 0\n")
        for same in [True, False]:
            for end in [301, 501, 1001, 1301, 1400, 1599, 1600, 2000, 4200]:
                output = subprocess.check_output(
                    [exe, p], input=collision(same, O + end, C + 10)
                )
                cases = [
                    list(map(int, l.split()[2:]))
                    for l in output.decode().splitlines()
                    if l.startswith("case ")
                ]
                for k, cost in enumerate([300, 50, 100, 225, 375, 600, 1000]):
                    iso = 101 + 4 * cost
                    shared = 99 + 5 * cost
                    hit = int(iso < end <= shared)
                    x, y = (hit, 0) if same else (0, hit)
                    assert cases[k] == [1, int(end <= iso), x, y, x, y], (
                        cases[k],
                        end,
                        k,
                    )
                assert cases[7][2] == cases[7][3] and cases[7][4:] == [0, 0]
                assert (
                    cases[9] == cases[10]
                    and cases[9][2:] == [0] * 4
                    and cases[11] == cases[0]
                )
    print(
        "Passed 18 collision/deadline scenarios, all costs, W1 and filtered workloads"
    )

if mode == "candidate":
    import random
    from placement import fit
    from co_burst import place_co_burst

    for seed in range(25):
        gen = random.Random(seed)
        raw = {str(s): [gen.randrange(300) for _ in range(14)] for s in range(12)}
        counts = {s: sum(v) for s, v in raw.items()}
        sparse = {
            s: [
                (b << 32) + n
                for b, n in enumerate(v)
                if sum(x[b] for x in raw.values()) > 333
            ]
            for s, v in raw.items()
        }
        _, owners, meta = fit(counts, sparse, 14)
        expected, cost, _ = place_co_burst(
            {s: {b: n * 300 for b, n in enumerate(v)} for s, v in raw.items()},
            2,
            100000,
        )
        assert owners == expected and cost == meta["objective"]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "owners"
        for a, b, key in [
            (worker, 1 - worker, "rescues"),
            (1 - worker, worker, "harms"),
            (worker, worker, "both"),
        ]:
            p.write_text(f"AAPL\t{a}\t{b}\n")
            out = subprocess.check_output(
                [exe, p], input=collision(True, O + 1400, C + 10)
            )
            r = {k: int(v) for k, v in (l.split() for l in out.decode().splitlines())}
            assert r[key] == 1 and r["fallback"] == 1 and r["eligible"] == 1
    print("25 reference fits plus rescue, harm, fallback and agreement passed")

if mode in ("pair", "tier"):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "owners"
        for same, deadline, key in [
            (True, 1400, "rescues"),
            (False, 1400, "harms"),
            (True, 1301, "intrinsic"),
            (True, 1599, "rescues"),
        ]:
            p.write_text(f"AAPL\t{1 - worker}\n")
            data = collision(same, O + deadline, C + 10)
            result = subprocess.check_output([exe, p], input=data)
            r = {
                k: int(v) for k, v in (l.split() for l in result.decode().splitlines())
            }
            assert (
                r[key] == 1
                and r["eligible"] == r["censored"] == r["fallback"] == 1
                and r["jobs"] == 6
            ), r
        for owners, wire in [
            ("AAPL\t2\n", data),
            ("AAPL\t0\n" * 2, data),
            ("AAPL\t0\n", data[:-3]),
        ]:
            p.write_text(owners)
            bad = subprocess.run([exe, p], input=wire, capture_output=True)
            assert bad.returncode and not bad.stdout
    print(
        "Rescue, harm, intrinsic, equality, fallback, invalid map and corruption checks passed"
    )
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "owners"
        p.write_text(f"AAPL\t{worker}\n")
        for d, m, eligible in [(C, C + 10, 0), (C - 1, C + 10, 1), (C - 1, C - 2, 0)]:
            ts = [0, 0, 1, O + 1, O + 2, O + 2, O + 3, O + 3, d, m, C + 20]
            wire = b"".join(
                f[:7] + t.to_bytes(6, "big") + f[13:]
                for f, t in sorted(zip(frames, ts), key=lambda x: x[1])
            )
            proc = subprocess.run(
                [exe, p], input=synthetic_gzip(wire), capture_output=True
            )
            if eligible:
                assert not proc.returncode and b"eligible 1\n" in proc.stdout
            else:
                assert (
                    proc.returncode
                    and not proc.stdout
                    and b"unreconciled" in proc.stderr
                )
        same = subprocess.check_output(
            [exe, p], input=collision(True, O + 1400, C + 10)
        )
        assert b"both 1\n" in same and b"rescues 0\n" in same and b"harms 0\n" in same
    print(
        "Scheduled cutoff, early signal close, zero exposure rejection and identical placement passed"
    )
    import gzip

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "owners"
        p.write_text(f"AAPL\t{1 - worker}\n")
        raw = gzip.decompress(collision(True, O + 1400, C + 10))
        ref = subprocess.check_output([exe, p], input=synthetic_gzip(raw))
        first = frames[1]
        index = raw.index(frames[5][:7] + (O + 101).to_bytes(6, "big"))
        repeat = first[:7] + (O + 101).to_bytes(6, "big") + first[13:]
        for variant in [
            repeat,
            repeat[:-1] + b"X",
            repeat[:13] + b"ZZZZ" + repeat[17:],
            repeat[:3] + b"\x00\x03" + repeat[5:],
        ]:
            response = subprocess.run(
                [exe, p],
                input=synthetic_gzip(raw[:index] + variant + raw[index:]),
                capture_output=True,
            )
            if variant == repeat:
                assert (
                    not response.returncode
                    and b"repeat " in response.stderr
                    and ref.splitlines()[1:] == response.stdout.splitlines()[1:]
                )
            else:
                assert response.returncode and not response.stdout
    print(
        "Exact repeat preserved open book and timing. Changed metadata, symbol and conflicting locate rejected."
    )
    from ledger import reconcile

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "map"
        p.write_text(f"AAPL\t{1 - worker}\n")
        ledger = Path(td) / "ledger"
        data = subprocess.check_output(
            [exe, p, ledger], input=collision(True, O + 1400, C + 10)
        )
        r, rows = reconcile(data, ledger)
        assert r["rescues"] == 1 and rows["AAPL"][2] == 1
        saved = ledger.read_bytes()
        again = subprocess.run(
            [exe, p, ledger],
            input=collision(True, O + 1400, C + 10),
            capture_output=True,
        )
        assert again.returncode and not again.stdout and saved == ledger.read_bytes()
        for malformed in (
            data + b"jobs 6\n",
            data + b"extra 1\n",
            data.replace(b"frames ", b"other "),
        ):
            try:
                reconcile(malformed, ledger)
            except ValueError:
                pass
            else:
                raise AssertionError("invalid totals accepted")
        ledger.write_text(ledger.read_text() * 2)
        try:
            reconcile(data, ledger)
        except ValueError:
            pass
        else:
            raise AssertionError("duplicate rows accepted")
    print("Symbol reconciliation and duplicate rejection passed")

if mode == "tier":
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "map"
        p.write_text(f"AAPL\t{1 - worker}\n")

        def change(b, i, x):
            return b[:i] + x + b[i + 1 :]

        base = change(first, 34, b"2")
        before = raw.replace(first, base + frame(b"S", 0, 0, b"S"), 1)
        q = before.index(bytes([0, 36, 65, 0, 2]))
        update = base[:7] + (O - 1).to_bytes(6, "big") + base[13:]
        revision = change(update, 34, b"1")

        def attempt(binary, msg):
            return subprocess.run(
                [binary, p], input=synthetic_gzip(msg), capture_output=True
            )

        reference = attempt(exe, before)
        assert reference.returncode == 0
        for record in [revision, revision + revision]:
            wire = before[:q] + record + before[q:]
            strict = attempt(o / "pair", wire)
            assert (
                strict.returncode
                and not strict.stdout
                and b"changed directory payload" in strict.stderr
            )
            ok = attempt(exe, wire)
            assert (
                not ok.returncode
                and ok.stderr.count(b"tier ") == 1
                and reference.stdout.splitlines()[1:] == ok.stdout.splitlines()[1:]
            ), ok
        for rec in [
            change(revision, 33, b"X"),
            change(revision, 13, b"X"),
            change(revision, 34, b"3"),
            revision + update,
            revision[:7] + O.to_bytes(6, "big") + revision[13:],
        ]:
            fail = attempt(exe, before[:q] + rec + before[q:])
            assert fail.returncode and not fail.stdout
    print(
        "Old rejection reproduced. Tier correction and repeat preserve scores. Other metadata, symbol, invalid tier, reversal and scheduled-open changes rejected."
    )

if mode in ("candidate", "pair", "tier", "grid"):
    with tempfile.TemporaryDirectory() as td:
        owners = Path(td) / "map"
        value = {"candidate": "0\t1", "grid": "1 3 0"}.get(mode, "1")
        for bad in (
            "",
            "AAPL\t" + value + " extra\n",
            "AAPL\t9\n",
            ("AAPL\t" + value + "\n") * 2,
        ):
            owners.write_text(bad)
            attempt = subprocess.run(
                [exe, owners],
                input=collision(True, O + 1400, C + 10),
                capture_output=True,
            )
            assert attempt.returncode and not attempt.stdout
        owners.write_text("AAPL\t" + value + "\n")
        attempt = subprocess.run(
            [exe, owners],
            input=collision(True, O + 1400, C + 10)[:-1],
            capture_output=True,
        )
        assert attempt.returncode and not attempt.stdout

if mode == "candidate":
    from placement import fit_files

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "counts.tsv"
        p.write_text("1\tA\t334\nT\tA\t334\nT\tB\t0\n")
        assert fit_files([p])[2]["objective"] == 40000
        try:
            fit_files([p, p])
        except ValueError:
            pass
        else:
            raise AssertionError("same training file accepted twice")
        for bad in (
            "T\tA\t-1\n",
            "0\tA\t334\nT\tB\t334\n",
            "0\tA\t334\n0\tA\t1\nT\tA\t335\n",
            "0\tA\t333\nT\tA\t333\n",
        ):
            p.write_text(bad)
            try:
                fit_files([p])
            except ValueError:
                pass
            else:
                raise AssertionError("bad session accepted")

if mode == "controls":
    from placement import fit
    from co_burst import place_co_burst
    import random

    for width in (10000, 100000, 1000000):
        for seed in range(12):
            rng = random.Random(seed)
            raw = {str(s): [rng.randrange(width // 600) for _ in range(20)] for s in range(9)}
            counts = {s: sum(v) for s, v in raw.items()}
            sparse = {s: [(i << 32) + n for i,n in enumerate(v)
                          if 300*sum(x[i] for x in raw.values()) > width] for s,v in raw.items()}
            _, owners, meta = fit(counts, sparse, 20, width)
            ref, cost, _ = place_co_burst(
                {s: {i: n*300 for i,n in enumerate(v)} for s,v in raw.items()}, 2, width)
            assert owners == ref and cost == meta["objective"]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "owners"
        data = collision(True, O + 1400, C + 10)
        for a in [worker, 1-worker]:
            valid = "AAPL\t" + str(a) + str(1-a)*26 + "\n"
            p.write_text(valid)
            rows = subprocess.check_output([exe,p], input=data).splitlines()
            assert len(rows)==28 and rows[0].split()[1:]==b"6 1 0 1 1".split()
            for row in rows[2:]:
                assert list(map(int,row.split()[:4])) == ([0,1,0,0] if a==worker else [1,0,1,0])
        for text,wire in [(valid*2,data),(valid[:-2],data),(valid,data[:-2]),("AAPL\t"+"2"*27,data)]:
            p.write_text(text)
            bad=subprocess.run([exe,p],input=wire,capture_output=True)
            assert bad.returncode and not bad.stdout

if mode == "windows":
    data=collision(True,O+1400,C+10)
    out=subprocess.check_output([exe],input=data)
    assert list(struct.unpack("=6Q",out))==[2,1,1,1,1,1]
    import collections
    packed=bytearray()
    expected=collections.Counter()
    for segment in range(3):
        for tick,loc,n in [(0,1,334),(1,2,35),(19,2,301),(20,1,334),(59999999,2,3334)]:
            packed.extend(struct.pack("=Q", ((segment*60000000+tick)<<16)|loc)*n)
            for a,width in enumerate([2,2,20,20,200,200]):
                expected[a,segment,(tick+(a%2)*width//2)//width,loc]+=n
    cmd=[o/"rotate","0"]
    out=subprocess.check_output(cmd,input=packed)
    assert out==subprocess.check_output(cmd,input=packed)
    seen={}
    rotated=collections.defaultdict(list)
    for row in out.splitlines():
        if row.startswith(b"T "):
            continue
        a,s,b,l,n=map(int,row.split())
        if a<6:
            seen[a,s,b,l]=n
        else:
            assert 0<=b<3000000
            rotated[a,s,l].append(n)
    assert seen=={k:n for k,n in expected.items()
                  if sum(v for j,v in expected.items() if j[:3]==k[:3])*300>
                  [10000,100000,1000000][k[0]//2]}
    for a in range(6,25):
        for s in range(3):
            assert sorted(rotated[a,s,1])==[334,334]
            assert sorted(rotated[a,s,2])==[336,3334]
    for bad in (packed[:-1],packed[:8],packed+bytes(8)):
        assert subprocess.run(cmd,input=bad,capture_output=True).returncode
