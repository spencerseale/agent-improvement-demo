"""Work out what a PR's evals run on, and pin it so both runs match.

Reads an optional ```braintrust block from the pull request description (PR_BODY):

    ```braintrust
    dataset: pattern-my-dataset
    scorers: my-code-scorer, my-llm-judge
    trials: 1
    min_score: 0.8
    max_drop: 0.1
    ```

Every key is optional. Missing keys fall back to the repo variables (EVAL_DATASET,
EVAL_SCORERS, EVAL_TRIALS, EVAL_MIN_SCORE, EVAL_MAX_DROP), then to the defaults below.
With no dataset set anywhere, it uses the newest dataset whose name starts with
EVAL_DATASET_PREFIX (if that is set).
It then looks up the dataset's current version and each scorer's current version in
Braintrust, so the base and head runs use exactly the same rows and scorer definitions.

Writes the result to $GITHUB_OUTPUT (or prints it when run locally).
"""

import json
import os
import re
import subprocess
import sys

PROJECT = os.environ.get("BRAINTRUST_PROJECT", "")
DATASET_PREFIX = os.environ.get("EVAL_DATASET_PREFIX", "")
KEYS = ("dataset", "dataset_version", "scorers", "trials", "min_score", "max_drop")
DEFAULTS = {"trials": "1", "min_score": "0.8", "max_drop": "0.1"}


def bt_json(*args: str):
    result = subprocess.run(["bt", *args, "--json"], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"`bt {' '.join(args)}` failed: {result.stderr.strip() or result.stdout.strip()}")
    return json.loads(result.stdout)


def parse_body(body: str) -> dict:
    match = re.search(r"```braintrust\s*\n(.*?)```", body or "", re.S)
    if not match:
        return {}
    settings = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        key = key.strip().lower()
        if sep and key in KEYS and value.strip():
            settings[key] = value.strip()
    return settings


def main() -> None:
    if not PROJECT:
        sys.exit("Set BRAINTRUST_PROJECT.")
    from_body = parse_body(os.environ.get("PR_BODY", ""))
    config = {
        key: from_body.get(key) or os.environ.get(f"EVAL_{key.upper()}") or DEFAULTS.get(key, "")
        for key in KEYS
    }

    datasets = bt_json("datasets", "list", "-p", PROJECT)
    if not config["dataset"]:
        candidates = [d for d in datasets if DATASET_PREFIX and d["name"].startswith(DATASET_PREFIX)]
        if not candidates:
            sys.exit(
                f"No dataset chosen: set `dataset:` in the PR description or the EVAL_DATASET "
                f"variable{f', or create a {DATASET_PREFIX}* dataset in {PROJECT}' if DATASET_PREFIX else ''}."
            )
        config["dataset"] = max(candidates, key=lambda d: d["created"])["name"]
    dataset = next((d for d in datasets if d["name"] == config["dataset"]), None)
    if dataset is None:
        sys.exit(f"No dataset named '{config['dataset']}' in {PROJECT}.")
    if not config["dataset_version"] or config["dataset_version"] == "latest":
        rows = bt_json(
            "sql",
            f"SELECT max(_xact_id) AS version FROM dataset('{dataset['id']}') "
            "WHERE created > now() - interval 3650 day",
        )["data"]
        config["dataset_version"] = (rows[0] or {}).get("version") or ""

    scorers = {s["slug"]: s for s in bt_json("scorers", "list", "-p", PROJECT)}
    wanted = [s.strip() for s in config["scorers"].split(",") if s.strip()] or list(scorers)
    missing = [s for s in wanted if s not in scorers]
    if missing:
        sys.exit(f"Scorers not found in {PROJECT}: {', '.join(missing)}")
    if not wanted:
        sys.exit(f"No scorers in {PROJECT}.")
    config["scorers"] = ",".join(wanted)
    config["scorer_versions"] = json.dumps({slug: scorers[slug]["_xact_id"] for slug in wanted})
    config["source"] = "PR description" if from_body else "repo variables / defaults"

    lines = [f"{key}={value}" for key, value in config.items()]
    print("\n".join(lines))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
