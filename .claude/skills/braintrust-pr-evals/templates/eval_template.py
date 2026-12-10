"""Template eval for PR evals. Copy to your repo (e.g. evals/eval_pr.py), fill in the
DEFAULT_* values with the dataset and scorers you created in Braintrust, and write task().

    bt eval evals/eval_pr.py              # uses the defaults below
    bt eval evals/eval_pr.py --first 3    # quick smoke test

The CI workflow overrides the defaults with environment variables:

    BRAINTRUST_PROJECT     project that holds the dataset and saved scorers
    EVAL_DATASET           dataset name
    EVAL_DATASET_VERSION   pin the dataset version (optional; latest if unset)
    EVAL_SCORERS           comma-separated scorer slugs
    EVAL_SCORER_VERSIONS   JSON {slug: version} to pin scorer versions (optional)
    EVAL_TRIALS            runs per row (optional; default 1)
    EVAL_EXPERIMENT        experiment name (optional)
    EVAL_GIT_REF           recorded in experiment metadata (optional)
"""

import json
import os
import subprocess

from braintrust import Eval, init_dataset, init_function

# FILL IN: the Braintrust project, dataset and scorers this eval runs on.
DEFAULT_PROJECT = "<project>"
DEFAULT_DATASET = "<dataset name>"
DEFAULT_SCORERS = ["<scorer-slug>", "<scorer-slug>"]  # [] = every scorer in the project

PROJECT = os.environ.get("BRAINTRUST_PROJECT") or DEFAULT_PROJECT
DATASET = os.environ.get("EVAL_DATASET") or DEFAULT_DATASET
DATASET_VERSION = os.environ.get("EVAL_DATASET_VERSION") or None
SCORER_VERSIONS = json.loads(os.environ.get("EVAL_SCORER_VERSIONS") or "{}")
TRIALS = int(os.environ.get("EVAL_TRIALS") or 1)


def task(input, hooks):
    """FILL IN: call your app's real entry point with one row's input and return its output.

    Import the entry point rather than reimplementing it, so each branch's run tests that
    branch's code. If the app reports an error, raise it so the row is recorded as an error.
    """
    # from my_app import handle_request
    # return handle_request(input)
    raise NotImplementedError("Replace task() with a call into your app.")


def saved_scorers() -> list:
    """Scorers saved in Braintrust (code scorers or LLM judges), called by slug."""
    result = subprocess.run(
        ["bt", "scorers", "list", "-p", PROJECT, "--json"], capture_output=True, text=True, check=True
    )
    saved = {s["slug"]: s["name"] for s in json.loads(result.stdout)}
    from_env = [s.strip() for s in os.environ.get("EVAL_SCORERS", "").split(",") if s.strip()]
    wanted = from_env or DEFAULT_SCORERS or list(saved)
    missing = [s for s in wanted if s not in saved]
    if missing:
        raise RuntimeError(f"Scorers not found in {PROJECT}: {', '.join(missing)}")
    scorers = []
    for slug in wanted:
        fn = init_function(PROJECT, slug, version=SCORER_VERSIONS.get(slug))
        fn.__name__ = saved[slug]  # report the score under the scorer's display name
        scorers.append(fn)
    return scorers


Eval(
    PROJECT,
    data=init_dataset(project=PROJECT, name=DATASET, version=DATASET_VERSION),
    task=task,
    scores=saved_scorers(),
    experiment_name=os.environ.get("EVAL_EXPERIMENT") or None,
    trial_count=TRIALS,
    metadata={
        "dataset": DATASET,
        "dataset_version": DATASET_VERSION,
        "scorer_versions": SCORER_VERSIONS or None,
        "git_ref": os.environ.get("EVAL_GIT_REF"),
    },
    max_concurrency=5,
)
