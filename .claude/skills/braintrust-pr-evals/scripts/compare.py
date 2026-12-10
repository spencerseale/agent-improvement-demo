"""Compare a PR's two eval runs (base branch vs PR branch) and decide pass or fail.

    python3 evals/compare.py results-base.jsonl results-head.jsonl

Each file is the `bt eval --jsonl` output of one run. Writes comment.md (the PR comment),
appends it to the GitHub Actions job summary, and writes result=pass|fail to $GITHUB_OUTPUT.

The PR fails if its average score is below MIN_SCORE, or more than MAX_DROP below the
base branch's average.
"""

import json
import os
import subprocess
import sys

PROJECT = os.environ.get("BRAINTRUST_PROJECT", "")
BASE_LABEL = os.environ.get("BASE_LABEL", "base")
HEAD_LABEL = os.environ.get("HEAD_LABEL", "PR")
MIN_SCORE = float(os.environ.get("MIN_SCORE") or 0.8)
MAX_DROP = float(os.environ.get("MAX_DROP") or 0.1)


def load_summary(path: str) -> dict | None:
    try:
        with open(path) as f:
            lines = [json.loads(line) for line in f if line.startswith("{") and '"experimentName"' in line]
    except FileNotFoundError:
        return None
    return lines[-1] if lines else None


def average(summary: dict) -> float:
    scores = [s["score"] for s in summary["scores"].values()]
    return sum(scores) / len(scores)


def row_changes(base: dict, head: dict) -> dict:
    """Per-scorer improved/regressed row counts from `bt experiments compare`."""
    result = subprocess.run(
        ["bt", "experiments", "compare", base["experimentName"], head["experimentName"],
         "-p", PROJECT, "--json"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return {}
    return {
        row["metric"]: row
        for row in json.loads(result.stdout)["rows"]
        if row["kind"] == "score" and row["role"] == "comparison"
    }


def config_line() -> str:
    parts = [
        f"dataset `{os.environ.get('EVAL_DATASET', '?')}` (version `{os.environ.get('EVAL_DATASET_VERSION') or 'latest'}`)",
        f"scorers `{os.environ.get('EVAL_SCORERS', '?')}`",
        f"trials {os.environ.get('EVAL_TRIALS') or 1}",
    ]
    return "Ran on " + ", ".join(parts) + f". Settings from the {os.environ.get('CONFIG_SOURCE', 'repo variables')}."


def main(base_path: str, head_path: str) -> tuple[str, str]:
    base, head = load_summary(base_path), load_summary(head_path)
    lines = [f"### Braintrust evals: `{BASE_LABEL}` vs `{HEAD_LABEL}`", "", config_line(), ""]

    if not base or not head:
        failed = [label for label, s in ((BASE_LABEL, base), (HEAD_LABEL, head)) if not s]
        lines.append(f"❌ The eval didn't finish on: {', '.join(f'`{f}`' for f in failed)}. See the job logs.")
        return "\n".join(lines), "fail"

    changes = row_changes(base, head)
    lines += [
        f"| Scorer | `{BASE_LABEL}` | `{HEAD_LABEL}` | Change | Rows improved | Rows regressed |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, head_score in head["scores"].items():
        base_score = base["scores"].get(name, {}).get("score")
        delta = None if base_score is None else head_score["score"] - base_score
        change = changes.get(name, {})
        lines.append(
            f"| {name} | {'' if base_score is None else f'{base_score:.0%}'} | {head_score['score']:.0%} "
            f"| {'' if delta is None else f'{delta:+.0%}'} | {change.get('improvements', '')} "
            f"| {change.get('regressions', '')} |"
        )
    base_avg, head_avg = average(base), average(head)
    lines.append(f"| **Average** | **{base_avg:.0%}** | **{head_avg:.0%}** | **{head_avg - base_avg:+.0%}** | | |")

    problems = []
    if head_avg < MIN_SCORE:
        problems.append(f"the average is {head_avg:.0%}, below the {MIN_SCORE:.0%} minimum")
    if head_avg < base_avg - MAX_DROP:
        problems.append(f"the average dropped {base_avg - head_avg:.0%} from `{BASE_LABEL}` (max {MAX_DROP:.0%})")
    result = "fail" if problems else "pass"
    lines += [
        "",
        f"❌ **Failed:** {'; '.join(problems)}." if problems else
        f"✅ **Passed:** average {head_avg:.0%} (minimum {MIN_SCORE:.0%}, max drop from `{BASE_LABEL}` {MAX_DROP:.0%}).",
        "",
        f"Experiments: [{base['experimentName']}]({base['experimentUrl']}) · "
        f"[{head['experimentName']}]({head['experimentUrl']})",
    ]
    return "\n".join(lines), result


if __name__ == "__main__":
    report, result = main(sys.argv[1], sys.argv[2])
    print(report)
    with open("comment.md", "w") as f:
        f.write(report + "\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report + "\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"result={result}\n")
    print(f"result={result}")
