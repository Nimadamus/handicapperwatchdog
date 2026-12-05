"""Monthly READ-ONLY accuracy audit. Reproduces: population extract (box, mode=ro) -> sitewide audit (impl B) -> new seeded sample -> candidate CSVs.
Labelling the sample is a separate step (batch txt files are written for reviewers); once labels*.jsonl exist re-run with --score.
usage: python monthly_audit.py <outdir> [--seed N] [--target 1230] [--exclude "<labels glob>"] [--score]
Run extract_pop.py on the box first (scp the pop.jsonl.gz into <outdir>); this script never writes to production or Desktop."""
import sys, os, subprocess, argparse, datetime as dt
H = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser(); ap.add_argument("outdir"); ap.add_argument("--seed", type=int, default=int(dt.date.today().strftime("%Y%m%d")))
ap.add_argument("--target", type=int, default=1230); ap.add_argument("--exclude", default=""); ap.add_argument("--calib", default=""); ap.add_argument("--score", action="store_true")
a = ap.parse_args(); out = os.path.abspath(a.outdir); pop = os.path.join(out, "pop.jsonl.gz")
if "Desktop" in out: sys.exit("refusing to write to Desktop")
if not os.path.exists(pop): sys.exit("missing %s: run extract_pop.py on the box (read only) and copy pop.jsonl.gz here" % pop)
py = sys.executable; env = dict(os.environ, PYTHONIOENCODING="utf-8")
def run(*c): subprocess.run([py, os.path.join(H, c[0])] + list(c[1:]), check=True, env=env)
if not a.score:
    run("audit_py.py", pop, os.path.join(out, "audit_py"))
    cmd = ["build_sample.py", pop, os.path.join(out, "review"), "--seed", str(a.seed), "--target", str(a.target)]
    if a.exclude: cmd += ["--exclude", a.exclude]
    if a.calib: cmd += ["--calib", a.calib]
    run(*cmd); run("make_candidates.py", pop, os.path.join(out, "candidates"))
else:
    run("score_sample.py", os.path.join(out, "review"), os.path.join(out, "score.json"))
    run("eval_filters.py", pop, os.path.join(out, "review"))
