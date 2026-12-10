"""Eval the concierge on a dataset built from a Patterns finding.

    uv run bt eval evals/eval_patterns.py

- Task: the notebook's `guest_request()`, the same code path as production traffic.
- Data: a dataset in your project. Defaults to the newest `pattern-*` dataset;
  set EVAL_DATASET to pick another.
- Scores: every scorer saved in your project (the ones Loop created). Set
  EVAL_SCORERS to a comma-separated list of slugs to use only some of them.
- Experiment name: set EVAL_EXPERIMENT (e.g. "baseline", "after-fix") to tell runs apart.
- Pinning (used by CI so two runs see identical data and scorers):
  EVAL_DATASET_VERSION pins the dataset version, EVAL_SCORER_VERSIONS is a JSON object
  of {slug: version}, and EVAL_TRIALS runs each row more than once.

The project comes from the notebook (PARTICIPANT / BRAINTRUST_PROJECT), so this runs
against each attendee's own project with no edits.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_DIR))

from braintrust import Eval, init_dataset, init_function  # noqa: E402

# Run the notebook headless to get the agent exactly as it's defined there.
# Cells that call the model or log traces sit behind buttons, so nothing runs by accident.
from workshop import MODEL, PARTICIPANT, PROJECT_NAME, app  # noqa: E402

_, notebook = app.run()
guest_request = notebook["guest_request"]


def _bt_json(*args: str):
    result = subprocess.run(["bt", *args, "-p", PROJECT_NAME, "--json"], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"`bt {' '.join(args)}` failed: {result.stderr.strip() or result.stdout.strip()}")
    return json.loads(result.stdout)


def pick_dataset() -> str:
    if os.environ.get("EVAL_DATASET"):
        return os.environ["EVAL_DATASET"]
    datasets = [d for d in _bt_json("datasets", "list") if d["name"].startswith("pattern-")]
    if not datasets:
        raise RuntimeError(f"No pattern-* dataset in {PROJECT_NAME}. Build one in notebook section 4.")
    return max(datasets, key=lambda d: d["created"])["name"]


def pick_scorers() -> dict[str, str]:
    """Return {slug: display name} for the scorers to run."""
    saved = {s["slug"]: s["name"] for s in _bt_json("scorers", "list")}
    slugs = list(saved)
    wanted = [s.strip() for s in os.environ.get("EVAL_SCORERS", "").split(",") if s.strip()]
    if wanted:
        missing = sorted(set(wanted) - set(slugs))
        if missing:
            raise RuntimeError(f"Scorers not found in {PROJECT_NAME}: {', '.join(missing)}")
        slugs = wanted
    if not slugs:
        raise RuntimeError(f"No scorers in {PROJECT_NAME}. Create them with Loop (notebook section 5).")
    return {slug: saved[slug] for slug in slugs}


def saved_scorer(slug: str, name: str):
    """Call a scorer saved in Braintrust, reporting its score under the scorer's name."""
    fn = init_function(PROJECT_NAME, slug, version=SCORER_VERSIONS.get(slug))
    fn.__name__ = name
    return fn


DATASET = pick_dataset()
DATASET_VERSION = os.environ.get("EVAL_DATASET_VERSION") or None
SCORERS = pick_scorers()
SCORER_VERSIONS = json.loads(os.environ.get("EVAL_SCORER_VERSIONS") or "{}")
TRIALS = int(os.environ.get("EVAL_TRIALS") or 1)


def task(question: str, hooks) -> str:
    result = guest_request(
        question,
        metadata={"participant": PARTICIPANT, "source": "eval", "channel": "eval"},
    )
    if result["error"]:
        raise RuntimeError(result["error"])
    return result["answer"]


Eval(
    PROJECT_NAME,
    data=init_dataset(project=PROJECT_NAME, name=DATASET, version=DATASET_VERSION),
    task=task,
    scores=[saved_scorer(slug, name) for slug, name in SCORERS.items()],
    experiment_name=os.environ.get("EVAL_EXPERIMENT") or None,
    trial_count=TRIALS,
    metadata={
        "model": MODEL,
        "dataset": DATASET,
        "dataset_version": DATASET_VERSION,
        "scorers": list(SCORERS),
        "scorer_versions": SCORER_VERSIONS or None,
        "git_ref": os.environ.get("EVAL_GIT_REF"),
    },
    max_concurrency=5,
)
