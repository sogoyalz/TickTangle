"""Strict replay TSV reader. Spill ordered events to a temporary SQLite database."""
import hashlib
import re
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager

MASKS = "nontrading auction missing_side zero_price locked_or_crossed session_end book_reset".split()
TYPES = "AFECXDU"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(s):
    require(re.fullmatch(r"0|[1-9][0-9]{0,19}", s) and int(s) < 2**64, "invalid unsigned integer")
    return int(s)


def records(source, digest):
    for raw in source:
        require(raw.endswith(b"\n") and b"\r" not in raw, "noncanonical receipt")
        if raw.startswith(b"receipt_sha256\t"):
            require(raw == f"receipt_sha256\t{digest.hexdigest()}\n".encode() and not source.read(1),
                    "invalid replay receipt digest")
            return
        digest.update(raw)
        yield raw[:-1].decode("ascii").split("\t")
    raise ValueError("receipt has no final digest")


def check_witnesses(db, witnesses, expect, cost):
    for key, worker, target, begin, arrival, start, finish, own, deadline in witnesses:
        expect("busy", key, worker, begin, arrival, start, finish, own)
        removals = {}
        for ordinal, loc, t, s, end in db.execute(
                "select id,loc,t,s,f from job where id<? and t>=? and w=? order by id", (key, begin, worker)):
            role = "completed_before_arrival" if end <= arrival else "in_service" if s < arrival else "queued_ahead"
            expect("ahead", key, ordinal, loc, s, end, role, max(0, end - max(s, arrival)))
            if loc != target:
                removals.setdefault(loc, s)
            for rival in removals:
                if loc != rival:
                    removals[rival] = max(removals[rival], t) + cost
        for rival, ready in sorted(removals.items()):
            result = max(ready, arrival) + cost
            expect("remove", key, rival, result, finish-result, int(result < deadline))


def parse(db, rows, consume):
    population = hashlib.sha256()
    # Exclude all worker assignments and modeled timings from the identity
    # shared by cost settings. Retain version prices, barriers, masks and jobs.
    ledger = hashlib.sha256()
    events = hashlib.sha256()

    def take(tag, size):
        fields = next(rows, [])
        require(len(fields) == size+1 and fields[0] == tag, f"expected complete {tag} row")
        consume(fields)
        return fields[1:]

    def expect(tag, *values):
        require(take(tag, len(values)) == list(map(str, values)), f"inconsistent {tag} row")

    def sha(tag):
        value, = take(tag, 1)
        require(re.fullmatch("[a-f0-9]{64}", value), "invalid SHA-256")
        return value

    schema = number(take("ticktangle_replay_receipt", 1)[0])
    require(schema in (5, 6), "unsupported receipt schema")
    archive = sha("archive_sha256")
    owner_pin = sha("owner_map_sha256") if schema == 6 else None
    c, w, *options = take("config", 6)
    cost, workers = number(c), number(w)
    require(cost and 0 < workers <= 65535 and options == [
        "explicit_symbol_map" if schema == 6 else "locate_mod_workers",
        "exchange_ns_reject_inversions", "ordinal_ties", "full_session"], "invalid config")
    total, instruments, jobs, eligible, expired, censored, intrinsic, recoverable = map(number, take("totals", 8))
    db.executescript("""
        create table job(id integer primary key, loc, t, s, f, own, w, begin);
        create table version(id integer primary key, loc, t, successor, deadline, reason, episode);
    """)
    messages, counts, masks = Counter(), Counter(), Counter()
    job_counts = Counter()
    symbols, owners, names = {}, {}, set()
    ready, isolated, busy = Counter(), Counter(), {}
    current = last = time = last_version = episode = 0
    previous = None
    phase = 0
    last_message = ""
    last_mask = -1
    for fields in rows:
        tag = fields[0]
        if tag in ("score", "busy", "ahead", "remove"):
            break
        if tag == "message":
            _, kind, n = fields
            require(not phase and len(kind) == 1 and kind in "SRHAFECXDUYLVWKJhNPQBI" and
                    kind > last_message and number(n), "invalid message inventory")
            messages[kind] = number(n)
            last_message = kind
        elif tag == "owner":
            _, loc, worker, padded = fields
            loc, worker = number(loc), number(worker)
            name = padded.rstrip(" ")
            require(phase < 2 and current < loc <= 65535 and worker < workers and
                    (schema == 6 or worker == loc % workers) and re.fullmatch("[ -~]{8}", padded)
                    and name and name not in names, "invalid directory or owner")
            require(previous is None, "missing terminal version")
            phase, current, last_version, previous, last_mask = 1, loc, 0, None, -1
            symbols[loc], owners[loc] = name, worker
            names.add(name)
            job_counts[name] = 0
        elif tag == "exclusion":
            _, loc, reason, n = fields
            require(phase == 1 and not last_version and number(loc) == current and reason in MASKS[:-1]
                    and MASKS.index(reason) > last_mask and 0 < number(n) <= total, "invalid exclusion")
            last_mask = MASKS.index(reason)
            masks[current, reason] = number(n)
        elif tag == "version":
            _, loc, key, t, bid, ask, successor, deadline, reason = fields
            loc, key, t, bid, ask = map(number, (loc, key, t, bid, ask))
            require(phase == 1 and loc == current and last_version < key <= total and
                    0 < bid < ask < 2**32, "invalid quote version")
            if previous:
                require(previous[:2] == (key, t) and previous[2:] != (bid, ask), "broken quote chain")
            else:
                episode += 1
            if reason == "-":
                successor, deadline = number(successor), number(deadline)
                require(key < successor <= total and t < deadline < 86400*10**9, "invalid deadline")
                previous = successor, deadline, bid, ask
            else:
                require(successor == deadline == "-" and masks[loc, reason], "invalid censor mask")
                previous = successor = deadline = None
            last_version = key
            db.execute("insert into version values(?,?,?,?,?,?,?)", (key, loc, t, successor, deadline, reason, episode))
        elif tag == "job":
            _, key, loc, kind, worker, t, s, f, os, of = fields
            key, loc, worker, t, s, f, os, of = map(number, (key, loc, worker, t, s, f, os, of))
            require(last < key <= total and loc in symbols and owners[loc] == worker and
                    len(kind) == 1 and kind in TYPES and time <= t < 86400*10**9, "invalid job identity")
            require((s, os) == (max(t, ready[worker]), max(t, isolated[loc])) and
                    (f, of) == (s+cost, os+cost) and f >= of, "invalid FIFO timing")
            if ready[worker] <= t:
                busy[worker] = t
            ready[worker], isolated[loc], last, time, phase = f, of, key, t, 2
            counts[kind] += 1
            job_counts[symbols[loc]] += 1
            db.execute("insert into job values(?,?,?,?,?,?,?,?)", (key, loc, t, s, f, of, worker, busy[worker]))
            events.update(f"{symbols[loc]}\t{kind}\t{t}\n".encode())
        else:
            raise ValueError("unknown receipt row")
        identity = fields[:2]+fields[3:] if tag == "owner" else fields[:4]+fields[5:6]+fields[8:] if tag == "job" else fields
        row = ("\t".join(identity)+"\n").encode()
        population.update(row)
        ledger.update(("\t".join(identity[:5])+"\n").encode() if tag=="job" else row)
        consume(fields)
    else:
        fields = None
    if fields:
        from itertools import chain
        rows = chain([fields], rows)
    require(previous is None, "missing terminal version")
    require(sum(messages.values()) == total and messages["S"] >= 4 and
            messages["R"] == instruments == len(owners) and jobs == sum(counts.values()) and
            all(counts[k] == messages[k] for k in TYPES), "inventory mismatch")
    require(all(masks[k, "session_end"] == 1 for k in owners) and
            sum(masks[k, "auction"] for k in owners) == messages["Q"], "incomplete boundary masks")
    masks_left = masks.copy()
    observed, witnesses = Counter(), []
    for key, loc, t, successor, deadline, f, own, worker, begin, next_id, reason in db.execute("""
        select v.id,v.loc,v.t,v.successor,v.deadline,j.f,j.own,j.w,j.begin,n.id,v.reason
        from version v left join job j on (v.id,v.loc,v.t)=(j.id,j.loc,j.t)
        left join version n on (v.successor,v.loc,v.deadline)=(n.id,n.loc,n.t) order by v.loc,v.id"""):
        require(f is not None and next_id == successor, "unmatched barrier or successor")
        if successor is None:
            masks_left[loc, reason] -= 1
            require(masks_left[loc, reason] >= 0, "unexplained censor")
            observed["censored"] += 1
            continue
        outcome = "on_time" if f < deadline else "intrinsic" if own >= deadline else "isolation_recoverable"
        expect("score", loc, key, successor, deadline-t, f, int(f >= deadline), own, f-own, outcome)
        observed[outcome] += 1
        if f >= deadline and observed[outcome] <= 8:
            witnesses.append((key, worker, loc, begin, t, f-cost, f, own, deadline))
    require((observed["censored"], observed["on_time"], observed["intrinsic"], observed["isolation_recoverable"])
            == (censored, eligible-expired, intrinsic, recoverable) and expired == intrinsic+recoverable,
            "score totals mismatch")
    require(all(masks[k, "missing_side"] or masks_left[k, "nontrading"] for k in isolated),
            "first book update lacks a boundary")
    check_witnesses(db, witnesses, expect, cost)
    require(next(rows, None) is None, "unexpected trailing records")
    require(sum(job_counts.values()) == jobs, "job counts disagree with inventory")
    return dict(schema=schema, archive_sha256=archive, owner_map_sha256=owner_pin, cost_ns=cost, workers=workers,
                messages=total, jobs=jobs, job_counts=job_counts,
                ledger_sha256=ledger.hexdigest(), semantic_sha256=events.hexdigest(), population_sha256=population.hexdigest(), symbols=symbols,
                owners={symbols[k]: v for k, v in owners.items()}, eligible=eligible, censored=censored,
                masks={f"{loc}/{reason}": n for (loc, reason), n in masks.items()})


def _envelope(source):
    """Verify before calling any consumer. Hash binary blocks without splitting every TSV row twice."""
    prefix = b"receipt_sha256\t"
    remaining = source.seek(0, 2) - (len(prefix) + 64 + 1)
    require(remaining > 0, "invalid replay receipt digest")
    source.seek(0)
    digest = hashlib.sha256()
    while remaining:
        chunk = source.read(min(remaining, 1 << 20))
        require(chunk, "receipt shortened during validation")
        digest.update(chunk)
        remaining -= len(chunk)
    trailer = prefix + digest.hexdigest().encode("ascii") + b"\n"
    require(source.read(len(trailer)+1) == trailer, "invalid replay receipt digest")
    full = digest.copy()
    full.update(trailer)
    return digest.digest(), full.hexdigest()


@contextmanager
def validated(path, consume=lambda fields: None):
    with closing(sqlite3.connect("")) as db, path.open("rb") as source:
        # Check the outer envelope first, then bind the exact bytes parsed.
        digest, file_pin = _envelope(source)
        source.seek(0)
        again = hashlib.sha256()
        try:
            meta = parse(db, records(source, again), consume)
        except (sqlite3.IntegrityError, OverflowError, KeyError, IndexError) as error:
            raise ValueError("invalid or duplicate receipt event") from error
        require(again.digest() == digest, "receipt changed during validation")
        yield dict(meta, receipt_sha256=digest.hex(), file_sha256=file_pin), db


def validate_receipt(path, consume=lambda fields: None):
    with validated(path, consume) as (meta, _):
        return meta
