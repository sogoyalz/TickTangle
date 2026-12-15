"""Run a validated archive replay and write its canonical receipt to stdout."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path


def write_receipt(executable, archive, cost_ns, workers, destination, owner_map=None, *, resolved_map=None):
    if owner_map is not None and resolved_map is not None:
        raise ValueError("supply a single placement map")
    map_bytes = owner_map.read_bytes() if owner_map is not None else resolved_map
    input_digest = hashlib.sha256()
    with (archive.open("rb") as source, tempfile.TemporaryFile() as rows,
          tempfile.TemporaryDirectory() as temporary):
        command = [str(executable.resolve()), str(cost_ns), str(workers)]
        if map_bytes is not None:
            placement = json.loads(map_bytes)
            if placement["schema"] != 1 or placement["workers"] != workers:
                raise ValueError("placement schema or worker count mismatch")
            if "lock_sha256" in placement:
                contents = {key: value for key, value in placement.items() if key != "resolved_sha256"}
                encoded = json.dumps(contents, sort_keys=True, separators=(",", ":")).encode("ascii")
                if hashlib.sha256(encoded).hexdigest() != placement["resolved_sha256"]:
                    raise ValueError("invalid resolved placement digest")
                if placement["cost_ns"] != cost_ns:
                    raise ValueError("service cost differs from the placement lock")
            names = placement["owners"]
            owner_rows = Path(temporary) / "owners.tsv"
            with owner_rows.open("w", encoding="ascii", newline="\n") as owner_file:
                for symbol, worker in sorted(names.items()):
                    if (not 1 <= len(symbol) <= 8 or symbol != symbol.rstrip(" ") or
                            any(not 0x20 <= ord(char) <= 0x7e for char in symbol) or
                            type(worker) is not int or not 0 <= worker < workers):
                        raise ValueError("invalid placement symbol or worker")
                    owner_file.write(f"{symbol}\t{worker}\n")
            command.append(str(owner_rows))
        with subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=rows,
        ) as replay:
            try:
                with replay.stdin as pipe:
                    while block := source.read(1024 * 1024):
                        input_digest.update(block)
                        pipe.write(block)
            except BrokenPipeError:
                # A rejected archive can close stdin before all bytes arrive.
                if replay.wait() == 0:
                    raise
            if replay.wait() != 0:
                raise ValueError("native replay rejected the run")

        receipt_digest = hashlib.sha256()
        archive_digest = input_digest.hexdigest()
        version = 5 if map_bytes is None else 6
        header = f"ticktangle_replay_receipt\t{version}\narchive_sha256\t{archive_digest}\n"
        if map_bytes is not None:
            if archive_digest != placement["archive_sha256"]:
                raise ValueError("placement was resolved for a different archive")
            header += f"owner_map_sha256\t{hashlib.sha256(map_bytes).hexdigest()}\n"
        header = header.encode("ascii")
        receipt_digest.update(header)
        destination.write(header)
        rows.seek(0)
        while block := rows.read(1024 * 1024):
            receipt_digest.update(block)
            destination.write(block)
        destination.write(f"receipt_sha256\t{receipt_digest.hexdigest()}\n".encode("ascii"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--cost-ns", type=int, required=True)
    parser.add_argument("--workers", type=int, required=True)
    placement = parser.add_mutually_exclusive_group()
    placement.add_argument("--owner-map", type=Path)
    placement.add_argument("--phase7-lock", type=Path)
    parser.add_argument("--lock-sha256", help="Phase 7 lock digest recorded before evaluation")
    parser.add_argument("--target-date", type=date.fromisoformat)
    parser.add_argument("--baseline", choices=("cpu", "hash"))
    parser.add_argument("--directory-receipt", type=Path, help="receipt supplying archive identity and stock directory")
    args = parser.parse_args()
    phase7_options = (args.lock_sha256, args.target_date, args.baseline, args.directory_receipt)
    if args.phase7_lock is not None and not all(phase7_options):
        parser.error("--phase7-lock requires --lock-sha256, --target-date, --baseline, and --directory-receipt")
    if args.phase7_lock is None and any(phase7_options):
        parser.error("Phase 7 options require --phase7-lock")
    try:
        resolved_map = None
        if args.phase7_lock is not None:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "placement"))
            from lock_maps import canonical
            from market_baseline_lock import COST_NS, resolve_market_lock

            if args.cost_ns != COST_NS:
                raise ValueError("service cost differs from the placement lock")
            lock = json.loads(args.phase7_lock.read_bytes())
            resolved = resolve_market_lock(lock, args.lock_sha256, args.baseline, args.workers,
                                           args.directory_receipt, args.target_date)
            resolved_map = canonical(resolved) + b"\n"
        write_receipt(args.executable, args.archive, args.cost_ns, args.workers, sys.stdout.buffer, args.owner_map,
                      resolved_map=resolved_map)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
