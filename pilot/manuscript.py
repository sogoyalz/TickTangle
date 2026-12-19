"""Build or independently regenerate a private manuscript from a completed model study."""
import argparse
from collections import Counter
from fractions import Fraction
import os
from pathlib import Path
import tempfile

import paper_data
import paper_figures
from paper_data import study, study_report, require, digest
from lock_maps import write_lock


def display(value):
    return "unavailable" if value is None else f"{value:.6g}"


def symbol(name):
    # Treat punctuation as literal text in Markdown, including delimiters and HTML.
    return "".join(c if c.isalnum() else f"&#{ord(c)};" for c in name)


def worst(rows):
    return sorted(((name,r) for name,r in rows.items() if r["eligible"]),
                  key=lambda item:(Fraction(item[1]["net"],item[1]["eligible"]),item[0]))[:10]


def decision(summary, days):
    outcome = summary["practical_pass"]
    if outcome is None:
        return "The decision is unavailable because no instrument reached 10,000 eligible versions."
    if outcome:
        return "All four descriptive margins were met on these dates."
    reasons = []
    totals = [row["total"] for row in days.values()]
    rates = [Fraction(10000*t["net"],t["eligible"]) for t in totals]
    if sum(rates) < len(rates):
        reasons.append("mean below 1 per 10,000")
    if min(rates) < -1:
        reasons.append("daily loss over 1 per 10,000")
    if not summary["fairness"]:
        reasons.append("instrument loss over 5 per 10,000")
    if sum(rate > 0 for rate in rates) < 2:
        reasons.append("fewer than two positive dates")
    require(reasons, "inconsistent practical decision")
    return "The descriptive rule failed ("+", ".join(reasons)+")."


def write_paper(folder, record, report, census, usage, witnesses):
    cfg = record["config"]
    synthetic = cfg["inventory"]["scope"]=="synthetic"
    label = "Synthetic rehearsal" if synthetic else "Historical model simulation"
    primary = report["2/300"]
    days = primary["days"]
    summary = primary["summary"]
    pooled = summary["exposure_weighted"]
    mean = summary["equal_day_per_10000"]
    verdict = decision(summary, days)
    scope = ("All sessions are generated. Calendar dates are fixture labels. No market result is available."
             if synthetic else "The observer is a simulated feed handler. The estimates describe these historical inputs only.")
    lines = []
    def say(text):
        lines.append(text+"\n")
    def table(header, rows):
        lines.append("|"+"|".join(header)+"|")
        lines.append("|"+"|".join(["---"]*len(header))+"|")
        for row in rows:
            require(len(row)==len(header),"incomplete manuscript table")
            lines.append("|"+"|".join(map(str,row))+"|")
        lines.append("")

    say("# When does shared processing make a quote expire?")
    say("**Private draft · "+label+" · Phase 7 v1**")
    say(scope)
    say("## Abstract")
    say("We compared two fixed assignments of instruments to two FIFO workers. Each displayed-book update costs "
        "an assumed 300 ns. Across "+str(pooled["eligible"])+" eligible price versions, CPU balancing rescued "
        +str(pooled["rescues"])+" versions and newly harmed "+str(pooled["harms"])+
        ". The equal-day change was **"+display(mean)+" per 10,000**. Positive values favor CPU balancing. "
        "Daily changes ranged from "+display(summary["daily_range"][0])+" to "+display(summary["daily_range"][1])+
        ". "+verdict+" Three dates support descriptive comparisons only.")
    say("## Mechanism and research question")
    say("Suppose B runs from 0 to 8, and A arrives at 1 with one unit of work. A's price changes again at 6. "
        "On the shared worker A finishes at 9, too late. Alone it finishes at 2. This invented timeline asks "
        "whether moving whole instruments between workers can recover that useful interval at a fixed worker count.")
    say("The project literature review separates historical line assignment (M2), predictive exchange load balancing "
        "(M3) and receiver freshness (S4). Our narrower question holds the ordered update stream fixed and asks "
        "which price changes arrive too late to be useful because of work from other instruments.")
    say("## Reconstruction and model")
    say("The ITCH reader uses each session's directory to resolve stock locates. An order ID identifies a live order. "
        "Adding, reducing, deleting or replacing an order changes the displayed quantity at its price. For example, "
        "removing the last bid at 101 exposes the next bid at 100 while the ask can stay at 103. A size-only change "
        "at 101 does not start a new price version.")
    say("    directory + ordered updates → books → final price pairs at each timestamp\n"
        "    training job counts → frozen assignments → shared and per-symbol FIFO clocks\n"
        "    completed clocks + later price changes → offline deadline join → paired counts")
    say("At equal exchange timestamps the final update of each valid group is its barrier. A baseline establishes "
        "the first pair. A distinct later pair starts a version. A halt, auction, missing side, zero price, locked or "
        "crossed book or session end can censor the pending version. Only versions with a successor in the same "
        "episode enter the denominator. Censored updates still consume service.")
    say("For arrival a, previous worker finish F and cost c, finish f = max(a, F) + c. The own-symbol clock f₀ "
        "uses the same recurrence and costs after deleting other symbols. Removing an earlier job can only leave "
        "the next start unchanged or move it earlier. Applying this argument successively gives f₀ ≤ f. At successor "
        "time n, f₀ ≥ n is intrinsic and f₀ < n ≤ f is recoverable. These disjoint cases account for every expiration.")
    say("## Data and frozen design")
    say("The first five dates determine ownership. Every supported job competes from initialization, including jobs "
        "outside the regular-hours window. Wire order resolves ties. A backwards exchange timestamp invalidates replay. "
        "The model uses exchange nanoseconds at 1× with no packet clock or observed producer lag.")
    table(["Date","Role","Frames","Names","Jobs","Adjacent ties","Eligible","Censored"],
          ([r["day"],r["phase"],r["frames"],r["symbols"],r["jobs"],r["adjacent_job_ties"],r["eligible"],r["censored"]] for r in census))
    say("Ties count adjacent jobs sharing a timestamp. Exclusions are recorded by reason and daily locate in "
        "[the exclusion table](tables/exclusions.csv). A boundary count can exceed the number of censored versions.")
    say("Stable hash takes the first eight bytes of SHA-256 of 1729, venue and symbol joined by colons, as an "
        "unsigned big-endian integer modulo worker count. CPU packing sorts descending by training work, breaking ties by "
        "name, and chooses the least-loaded worker, then the fewest names, then lowest worker ID. At constant cost, "
        "counts and work give identical assignments. Packing K keys for W workers costs O(K log K + KW). "
        "New symbols use the same hash. Neither assignment sees future quote deadlines.")
    say("## Primary results")
    table(["Session","Eligible","Intrinsic","Hash expired","CPU expired","Hash recoverable","CPU recoverable","Rescues","Harms","Net / 10k"],
          ([day,r["eligible"],r["intrinsic"],r["hash_expired"],r["cpu_expired"],r["hash_p"],r["cpu_p"],
            r["rescues"],r["harms"],display(r["net_per_10000"])] for day,r in
           [*((d,v["total"]) for d,v in days.items()),("Pooled",pooled)]))
    say("![Paired daily differences](paired.svg)")
    say("The primary mean weights each day equally. Pooling versions gives "+display(pooled["net_per_10000"])+
        " per 10,000. Relative reduction from hash is "+display(pooled["relative_reduction"])+
        " as a fraction and is undefined at zero hash misses. The [metric ledger](tables/metrics.csv) includes "
        "all denominators and rates. Extra lost time is min(f,n) − min(f₀,n). Relative to summed eligible lifetimes, "
        "that loss was "+display(pooled["hash_extra_lost_fraction"])+" under hash and "+
        display(pooled["cpu_extra_lost_fraction"])+" under CPU packing.")
    say("![Lifetime distributions](lifetimes.svg)")
    say("Each eligible lifetime appears once, regardless of how many maps were evaluated. The [exact cumulative counts]"
        "(lifetimes.csv) preserve ties. The chart rounds horizontal positions to one tenth of a pixel.")
    say("### Where the intervention helped or hurt")
    say("The first observed example of each transition is selected in date and source order. Numbers below are "
        "elapsed ns since arrival. Equality at the deadline is a miss.")
    if witnesses:
        table(["Transition","Date","Ordinal","Own","Hash","CPU","Deadline"],
              ([kind,r["day"],r["ordinal"],*[r[k]-r["arrival_ns"] for k in ("own_ns","hash_ns","cpu_ns","deadline_ns")]]
               for kind,r in witnesses.items()))
    else:
        say("Neither transition occurred.")
    say("A rescue is a hash miss that CPU avoided. A harm reverses that transition. Attributing a rescue to individual "
        "rivals can double count it. In the invented F3 example, two rivals each take three units before a one-unit "
        "target with deadline 6. Either removal changes finish 7 to 4, yet there is just one rescued version.")
    say("### Lowest instrument-level changes")
    table(["Name","Eligible","Rescues","Harms","Net / 10k","Guard applies"],
          ([symbol(k),r["eligible"],r["rescues"],r["harms"],display(r["net_per_10000"]),
            "yes" if r["eligible"]>=10000 else "no"] for k,r in worst(summary["symbols"])))
    say("Up to ten names with positive exposure are shown, ordered by exact net rate then name. Small denominators "
        "can dominate this ordering. [All instruments](tables/instruments.csv) include absent and zero-exposure cases. "
        "The practical rule requires a mean of at least 1 per 10,000, two positive days, no daily loss above 1 "
        "and no qualifying instrument loss above 5. At least one name must reach 10,000 pooled versions. "+verdict)
    say("## Diagnostics and sensitivity")
    table(["Workers","Cost ns","Role","Intrinsic","Hash recoverable","CPU recoverable","Equal day / 10k","Pooled / 10k"],
          ([w,c,"primary" if (w,c)==(2,300) else "overload" if c>=600 else "cost" if w==2 else "workers",
            r["intrinsic"],r["hash_p"],r["cpu_p"],display(s["equal_day_per_10000"]),display(r["net_per_10000"])]
           for w,c in study.SETTINGS for s in [report[f"{w}/{c}"]["summary"]] for r in [s["exposure_weighted"]]))
    say("Changing cost shifts both clocks and can turn a recoverable miss into an intrinsic one. The one-worker "
        "arms must agree. Adding rival service under fixed owners cannot reduce target completion times. See the "
        "[nested populations](tables/universe.csv) for target-only service, the training top 100 plus targets, "
        "and the full stream. The [daily settings](tables/daily.csv) and [time strata](tables/segments.csv) "
        "retain differences that a pooled rate can hide.")
    table(["Omitted block","Minimum mean / 10k","Maximum mean / 10k"],
          ([str(k)+" min",*[display(v) for v in (bounds or (None,None))]]
           for k,bounds in summary["omit_one_block_range"].items()))
    say("Each omission reuses the same scored observations and requires every date to retain exposure. The range "
        "describes sensitivity to removing a block. It cannot measure variation across market regimes. "
        "[Queue and latency ranges](tables/timing_ranges.csv) use nearest ranks. Tail reporting requires at least "
        "100 higher ranks and two relevant busy periods or quote episodes.")
    say("### Service occupancy")
    table(["Date","Assignment","Worker","Jobs in session","Busy ns in window","Busy fraction"],
          ([r["day"],r["arm"],r["worker"],r["full_session_jobs"],r["regular_busy_ns"],
            display(r["regular_busy_fraction"])] for r in usage))
    say("These fractions clip each service interval to 09:30–16:00 exchange time and divide by 23,400 seconds. "
        "They include work carried into the window. A short generated trace can occupy almost none of it. "
        "A low daily fraction can coexist with simultaneous bursts.")
    say("## Machine appendix and interpretation")
    say("This report contains no qualified machine transfer, hardware repeat or estimate of production latency. "
        "The 300 ns cost is assumed. Cache effects, service heterogeneity, timestamp resolution, admission lag "
        "and finite queues may change the ordering. No alternative clock, bucket tuning, shifted placebo or "
        "co-burst selection enters this reduced comparison. The experiment does not identify a trading outcome.")
    say("H1 remains unresolved without a credible calibrated cost and traffic floor. H2 requires a separate "
        "co-burst comparison. H3 requires alignment controls. H4 requires matched receiver and exchange clocks. "
        "The next discriminating check is the authorized two-day development pilot with calibration and resource "
        "review before any further market evaluation.")
    say("## Reproducibility and sources")
    say("The governing reference is the frozen Phase 7 protocol v1, SHA-256 `"+cfg["protocol_sha256"]+
        "`. The project's December 2026 reference ledger lists OPRA/SIAC, Dynamic Symbol Rebalancing FAQ v2.2 "
        "(M2), Parikh and Hassibi, Predictive Load Balancing for Financial Exchanges (M3), Nasdaq TotalView–ITCH "
        "5.0 (M5), and Yates et al., Age of Information (S4). These references describe the design context.")
    say("Source revision `"+cfg["source_commit"]+"`. The [session ledger](sessions.csv) binds dates and "
        "digests. The [attempt inventory](attempts.json) retains the complete input run histories. The "
        "[manifest](paper.json) binds the configuration, executable and output files. This draft reconstructs "
        "the fits and comparisons from validated receipts. Provider authenticity, authorization, source decoding "
        "and independent peer review require separate evidence. Retain all private files locally.")
    (folder/"MANUSCRIPT.md").write_text("\n".join(lines),encoding="utf-8")
    paper_figures.effects(folder,label,primary)
    paper_figures.lifetimes(folder,label,list(days))


def contents(root):
    files = {}
    for path in root.rglob("*"):
        require(not path.is_symlink(), "indirect paper output")
        if path.is_file() and path != root/"paper.json":
            files[path.relative_to(root).as_posix()] = study.sha(path)
    return files


def writer_sources():
    return {path.name:study.sha(path) for path in
            (Path(__file__),Path(paper_data.__file__),Path(paper_figures.__file__))}


def build(executable, fit, run, freeze_pin, evaluation_pin, output):
    output.mkdir(mode=0o700)
    stage = "inputs"
    try:
        sources = writer_sources()
        training = paper_data.bound_run(fit,freeze_pin,"freeze")
        evaluation = paper_data.bound_run(run,evaluation_pin,"evaluation")
        cfg = training["config"]
        inventory = study.check_inventory(cfg["inventory"],study.DEV+study.TEST)
        require(evaluation["freeze_pin"]==freeze_pin and
                evaluation["config_sha256"]==training["config_sha256"]==digest(study.config(executable,inventory)),
                "incompatible study, source or executable")
        stage = "reconcile"
        report,census,usage,witnesses = paper_data.rebuild(fit,run,training,evaluation,output)
        stage = "render"
        study_report.export(output/"tables",report,evaluation,study.TEST,study.SETTINGS)
        intended = {}
        study.bound_json(output/"attempts.json",dict(training=training["attempts"],evaluation=evaluation["attempts"]),intended)
        study.bound_json(output/"configuration.json",cfg,intended)
        write_paper(output,evaluation,report,census,usage,witnesses)
        stage = "finalize"
        files = contents(output)
        tables = study.load(output/"tables/report_manifest.json",files["tables/report_manifest.json"])
        require(tables.pop("report_sha256")==digest(tables) and tables["evaluation_sha256"]==evaluation_pin
                and tables["files"]=={name[7:]:sha for name,sha in files.items()
                                     if name.startswith("tables/") and name!="tables/report_manifest.json"}
                and all(files[name]==sha for name,sha in intended.items()), "report inputs or tables changed")
        require(sources==writer_sources() and digest(study.config(executable,inventory))==training["config_sha256"],
                "code or executable changed")
        paper_data.bound_run(fit,freeze_pin,"freeze")
        paper_data.bound_run(run,evaluation_pin,"evaluation")
        require(files==contents(output), "paper changed before finalization")
        body = dict(schema=1,scope=inventory["scope"],freeze_sha256=freeze_pin,
                    evaluation_sha256=evaluation_pin,config_sha256=training["config_sha256"],
                    executable_sha256=cfg["executable_sha256"],writers=sources,files=files)
        pin = digest(body)
        write_lock(output/"paper.json",dict(body,paper_sha256=pin),private=True)
        return pin
    except Exception as exc:
        write_lock(output/"failure.json",dict(stage=stage,freeze_pin=freeze_pin,evaluation_pin=evaluation_pin,**study.failure(exc)),private=True)
        raise


def verify(executable, fit, run, freeze_pin, evaluation_pin, output, paper_pin):
    require(not output.is_symlink() and not (output/"paper.json").is_symlink(),"indirect paper")
    proof = study.load(output/"paper.json")
    require(proof.pop("paper_sha256")==paper_pin==digest(proof) and
            proof["files"]==contents(output),"changed paper or incorrect pin")
    with tempfile.TemporaryDirectory() as scratch:
        fresh = build(executable,fit,run,freeze_pin,evaluation_pin,Path(scratch)/"paper")
        require(fresh==paper_pin and proof["files"]==contents(output)
                and study.sha(output/"paper.json")==study.sha(Path(scratch)/"paper/paper.json"),"independent regeneration differs")
    return paper_pin


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("build","verify"))
    parser.add_argument("output",type=Path)
    parser.add_argument("--fit",required=True,type=Path)
    parser.add_argument("--run",required=True,type=Path)
    parser.add_argument("--executable",required=True,type=Path)
    parser.add_argument("--freeze-pin",required=True)
    parser.add_argument("--evaluation-pin",required=True)
    parser.add_argument("--paper-pin")
    args = parser.parse_args()
    params = (args.executable,args.fit,args.run,args.freeze_pin,args.evaluation_pin,args.output)
    if args.command=="build":
        if args.paper_pin:
            parser.error("--paper-pin is only for verification")
        print(build(*params))
    else:
        if not args.paper_pin:
            parser.error("verification needs the retained paper pin")
        print(verify(*params,args.paper_pin))


if __name__=="__main__":
    main()
