"""Explain recoverable misses from a freshly replayed Warsaw stress matrix."""

from collections import Counter, defaultdict

from lock_maps import digest
from warsaw_quote_misses import TIE_ORDERS


def explain(row, cost):
    jobs = row["preceding"]
    arrival, due = row["arrival_ns"], row["deadline_ns"]
    rivals = {i for i, job in enumerate(jobs) if job["symbol"] != row["symbol"]}
    completed = {i for i in rivals if jobs[i]["finish_ns"] <= arrival}

    def finish(removed):
        ready = row["busy_begin_ns"]
        for i, job in enumerate(jobs):
            if i not in removed:
                ready = max(ready, job["arrival_ns"]) + cost
        return max(ready, arrival) + cost

    shared, isolated = finish(set()), finish(rivals)
    if (shared != row["finish_ns"] or isolated != row["isolated_finish_ns"] or
            not isolated < due <= shared):
        raise ValueError("invalid recoverable Warsaw stress miss")

    # For each removal count only the earliest ready time can improve a later finish.
    states = {0: (row["busy_begin_ns"], ())}
    for i, job in enumerate(jobs):
        updated = {n: (max(t, job["arrival_ns"]) + cost, path) for n, (t, path) in states.items()}
        if i in rivals:
            for n, (t, path) in states.items():
                candidate = (t, path + (i,))
                if n + 1 not in updated or candidate < updated[n + 1]:
                    updated[n + 1] = candidate
        states = updated
    count = min(n for n, (t, _) in states.items() if max(t, arrival) + cost < due)
    witness = states[count][1]
    if finish(witness) >= due:
        raise ValueError("Warsaw removal witness failed replay")

    earlier, outstanding = finish(completed), finish(rivals - completed)
    mechanism = {(True, True): "either_group", (True, False): "completed_only",
                 (False, True): "outstanding_only", (False, False): "both_required"}
    effects = []
    for i in sorted(rivals):
        end = finish({i})
        job = jobs[i]
        effects.append({"index": i, "symbol": job["symbol"], "source_row": job["source_row"],
                        "action": job["action"], "role": job["role_at_barrier"],
                        "advance_ns": shared - end, "rescued": end < due})
    return {"isolated_slack_ns": due - isolated, "added_delay_ns": shared - isolated,
            "late_ns": shared - due, "remove_completed_finish_ns": earlier,
            "remove_outstanding_finish_ns": outstanding, "mechanism": mechanism[earlier < due, outstanding < due],
            "minimum_rival_jobs": count, "example_indices": list(witness), "individual_effects": effects,
            "minimal_rescuing_sets": row["minimal_rescuing_sets"]}


def analyze(report):
    if report["scope"] != "warsaw_recoverable_miss_traces_stress":
        raise ValueError("expected Warsaw stress traces")
    cases = []
    identities = defaultdict(set)
    summaries = {}
    for day, session in report["sessions"].items():
        for tie, grid in session.items():
            for cost, settings in grid.items():
                for workers, methods in settings.items():
                    for method, rows in methods.items():
                        key = (tie, cost, workers, method)
                        stats = summaries.setdefault(key, {"mechanisms": Counter(), "minimum_jobs": Counter(),
                                                           "rescuing_rivals": Counter()})
                        for row in rows:
                            identity = day, row["symbol"], row["barrier_row"]
                            if identity in identities[key]:
                                raise ValueError("duplicate Warsaw stress barrier")
                            identities[key].add(identity)
                            result = explain(row, int(cost))
                            stats["mechanisms"][result["mechanism"]] += 1
                            stats["minimum_jobs"][str(result["minimum_rival_jobs"])] += 1
                            for group in result["minimal_rescuing_sets"]:
                                if len(group) == 1:
                                    stats["rescuing_rivals"][group[0]] += 1
                            cases.append({"day": day, "symbol": row["symbol"], "barrier_row": row["barrier_row"],
                                          "tie": tie, "cost_ns": int(cost), "workers": int(workers),
                                          "method": method, **result})
    summary = []
    for (tie, cost, workers, method), stats in summaries.items():
        here = identities[tie, cost, workers, method]
        other = identities[tie, cost, workers, "hash" if method == "cpu" else "cpu"]
        reverse = identities[TIE_ORDERS[1] if tie == TIE_ORDERS[0] else TIE_ORDERS[0], cost, workers, method]
        summary.append({"tie": tie, "cost_ns": int(cost), "workers": int(workers), "method": method,
                        "misses": len(here), "only_this_map": len(here - other),
                        "only_this_tie_order": len(here - reverse), **stats})
    def setting(item):
        return item["tie"], item["cost_ns"], item["workers"], item["method"]

    summary.sort(key=setting)
    cases.sort(key=lambda item: (*setting(item), item["day"], item["symbol"], item["barrier_row"]))
    body = {"schema": 1, "scope": "warsaw_stress_causes", "trace_sha256": report["report_sha256"],
            "distinct_barriers": len(set().union(*identities.values())), "summary": summary, "cases": cases}
    return {**body, "report_sha256": digest(body)}
