---
name: braintrust-pr-evals
description: Set up Braintrust evals as a GitHub Actions pull request check. On every PR it runs the same eval on the base branch and the PR branch with pinned dataset and scorer versions, compares the two experiments, comments the result on the PR and gates the merge. Per-PR settings (dataset, scorers, trials, thresholds) come from a ```braintrust block in the PR description. Use when asked to add Braintrust evals to CI/CD, run evals on pull requests, or gate PRs on eval scores.
---

# Braintrust PR evals

This skill sets up a PR check that answers one question: **does this PR make the app
better or worse than the branch it targets, on the same data and the same scorers?**

Everything it needs is in this folder:

| File | Copy to | What it does |
| --- | --- | --- |
| `templates/pr-evals.yml` | `.github/workflows/pr-evals.yml` | The workflow (3 jobs, below) |
| `scripts/ci_config.py` | `evals/ci_config.py` | Reads the PR description, pins dataset and scorer versions |
| `scripts/compare.py` | `evals/compare.py` | Compares the two experiments, writes the PR comment, decides pass/fail |
| `templates/eval_template.py` | `evals/eval_pr.py` (only if the repo has no eval yet) | An eval that follows the env contract below |

`ci_config.py` and `compare.py` use only the Python standard library and the `bt` CLI.
They run with the runner's `python3`, whatever language the app is written in.

## How the check works

On `pull_request` (`opened`, `synchronize`, `reopened`, and `edited` when the description
changes):

1. **Resolve eval settings** (`ci_config.py`). Reads the ```` ```braintrust ```` block from
   the PR description, falls back to repo variables, then defaults. Looks up the dataset's
   current version (`max(_xact_id)`) and each scorer's current version (`_xact_id` from
   `bt scorers list`), and passes them to both eval jobs. Both runs see identical rows and
   scorer definitions, even if someone edits the dataset or a scorer mid-run.
2. **Eval (base)** and **Eval (head)**, in parallel. They check out the PR's base commit and
   head commit, then run `bt eval "$EVAL_FILE" --jsonl`. Each creates an experiment named
   `pr<number>-<branch>-<sha7>`. Braintrust adds a suffix if that name already exists.
3. **Compare and comment** (`compare.py`). Runs `bt experiments compare <base> <head>` and
   posts a per-scorer table on the PR, editing its previous comment on re-runs. It fails the
   check if the PR branch's average score is below `min_score`, or more than `max_drop` below
   the base branch's average.

PR description block (every key optional):

````text
```braintrust
dataset: my-dataset
scorers: my-code-scorer, my-llm-judge
trials: 3
min_score: 0.7
max_drop: 0.1
```
````

`dataset_version: <xact id>` is also accepted, to pin an older dataset version.

## Prerequisites

The check has three parts. Only the first lives in the repo. The other two live in
Braintrust, and CI reads them and pins their versions but never creates them.

| Part | Lives in | Who makes it |
| --- | --- | --- |
| **Eval module**: a file that calls `Eval(...)` and defines the `task` | The repo (`EVAL_FILE`) | The coding agent (this skill, step 2) |
| **Dataset**: the rows to run | Braintrust | The user, beforehand: Loop, a dataset pipeline, the UI or the SDK |
| **Scorers**: code scorers or LLM judges | Braintrust | The user, beforehand: usually Loop, or `bt`/the UI |

The eval module has to be in the repo because it's the only part that changes between the
two runs. Each side runs its own checkout's `task`, which calls that branch's app code. The
dataset and scorers are references (`init_dataset(..., version=)` and
`init_function(..., version=)`), so both sides score against identical data and logic.

Check all of the following before writing any files. If any is missing or wrong, stop and
tell the user what to fix. Don't build the dataset or scorers yourself unless they ask.

- **The `bt` CLI** is installed and logged in (`bt status`). If not, the user installs it
  with `curl -fsSL https://bt.dev/cli/install.sh | bash` and logs in with `bt login --oauth`.
  Use `bt` for every Braintrust lookup in this skill. Add `--json` to anything you parse.
- **GitHub CLI** (`gh auth status`), and the repo has a GitHub remote.
- **The dataset exists:** `bt datasets list -p <project> --json`.
- **The dataset's rows fit the task.** Fetch a few with
  `bt datasets view <dataset> -p <project> --json --full --limit 3` and check each of these:
  - **`input` is exactly what the app's entry point takes.** For a chat agent that's usually
    the user's message, not a whole trace, a span list or a messages array. Datasets built
    from traces (especially by Loop or the UI) often store the full trace as `input`. The
    task then hands the app something it can't use: every row errors or scores 0 on both
    branches, and the comparison means nothing. Fix it in one of two ways:
    - ask the user to rebuild the dataset with `input` set to just the request (for Loop:
      "set input to just the user's question, the root span's input"); or
    - have `task()` extract the request from the stored trace, and say that you did.
  - **`expected` holds correct answers, not the app's original output.** Trace-derived
    datasets sometimes copy the trace's output into `expected`. Scorers built on that reward
    the old behavior, so a real fix shows up as a regression. If `expected` matches what the
    app said in the source traces, tell the user it needs real reference answers first.
  - **`expected` has the fields the scorers read.** For example, if a code scorer reads
    `expected.must_include`, every row needs it.
- **The scorers exist:** `bt scorers list -p <project> --json` returns at least one. For each
  one, read its logic in the same output: `function_data.data.code` for code scorers, or
  `prompt_data.prompt.messages` for LLM judges. Confirm it reads fields the dataset has
  (`input`, `output`, `expected`, `metadata`). A scorer built for a different dataset shape
  will quietly score everything 0 or 1.

## Steps

### 1. Look at the repo

Find out:
- the app's entry point the eval should call, and the type of its argument. It must match
  the dataset's `input`;
- whether an eval file already exists (`Eval(` in Python, `Eval(` from `braintrust` in TS);
- how dependencies are installed (`uv`, `pip`, `poetry`, `npm`, `pnpm`…).

Ask the user which Braintrust project, dataset and scorers to use if they haven't said.

### 2. Make the eval follow the env contract

The workflow drives the eval only through environment variables:

| Variable | Meaning |
| --- | --- |
| `BRAINTRUST_PROJECT` | Project with the dataset and scorers (required) |
| `EVAL_DATASET` | Dataset name (required) |
| `EVAL_DATASET_VERSION` | Pin the dataset version (`init_dataset(..., version=)`) |
| `EVAL_SCORERS` | Comma-separated scorer slugs (default: all saved scorers) |
| `EVAL_SCORER_VERSIONS` | JSON `{slug: version}` (`init_function(project, slug, version=)`) |
| `EVAL_TRIALS` | Runs per row (`trial_count=`) |
| `EVAL_EXPERIMENT` | Experiment name (`experiment_name=`) |
| `EVAL_GIT_REF` | Store in experiment metadata |

- **No eval yet:** copy `templates/eval_template.py` to `evals/eval_pr.py` and replace
  `task()` with a call into the app's real entry point. Don't reimplement the app in the eval.
  `task(input, hooks)` gets one row's `input` and returns the output the scorers see as
  `output`. If the app raises or returns an error, raise in `task()` so the row is recorded
  as an error, not scored as an empty answer.
- **An existing eval:** add the variables above to it. The key lines are
  `init_dataset(project=..., name=..., version=...)`,
  `init_function(project, slug, version=...)` for each scorer, `trial_count`, and
  `experiment_name`.
- **TypeScript:** use the same contract with `initDataset({ project, dataset, version })` and
  `initFunction({ projectName, slug, version })`.

### 3. Copy the CI files

Copy the files from the table above. Then edit `.github/workflows/pr-evals.yml` where it
says `CUSTOMIZE`:
- `EVAL_FILE`: the eval file's path.
- `EVAL_DATASET_PREFIX`: optional. If set, PRs that name no dataset use the newest dataset
  whose name starts with it.
- **Install dependencies**, in the `eval` job: the template uses `uv sync`. Replace it to
  match the repo, for example `actions/setup-node` + `npm ci`, with the run line
  `npx bt eval "$EVAL_FILE" --jsonl` or plain `bt eval`.
- If you put the scripts somewhere other than `evals/`, update the two `python3 evals/...`
  lines.

Leave the rest as it is: the base/head matrix, the artifact hand-off, the comment step and
the gate.

### 4. Test locally before pushing

Run the same steps the workflow runs, against the real project:

```bash
export BRAINTRUST_PROJECT=<project>
python3 evals/ci_config.py              # prints dataset, versions, scorers
export EVAL_DATASET=<dataset> EVAL_DATASET_VERSION=<version from above> \
       EVAL_SCORER_VERSIONS='<json from above>' EVAL_EXPERIMENT=local-pr-test
bt eval <eval file> --jsonl > results-head.jsonl
cp results-head.jsonl results-base.jsonl   # stand-in for the base run
BASE_LABEL=main HEAD_LABEL=local python3 evals/compare.py results-base.jsonl results-head.jsonl
```

`compare.py` should print a score table and `result=pass` or `result=fail`. Then sanity-check
the numbers. If every score is 0 (or 1), or the eval logged errors, recheck that `input` and
`expected` fit the task and scorers (see Prerequisites) before going further. Delete the test
experiments afterwards with `bt experiments delete <name> -p <project> --force`.

### 5. Configure GitHub

| Name | Kind | Value |
| --- | --- | --- |
| `BRAINTRUST_API_KEY` | **Secret** (required) | A Braintrust API key with access to the project. If the app calls models through the Braintrust gateway, the key's org needs those provider keys. |
| `BRAINTRUST_PROJECT` | Variable (required) | The project name |
| `EVAL_DATASET`, `EVAL_SCORERS`, `EVAL_TRIALS`, `EVAL_MIN_SCORE`, `EVAL_MAX_DROP` | Variables (optional) | Repo-wide defaults for PRs that don't set them |

Set variables yourself with `gh variable set <NAME> --body <value>`. **Ask the user to set
the secret themselves**, either in the repo's **Settings → Secrets and variables → Actions**
or with `gh secret set BRAINTRUST_API_KEY` (which prompts for the value). Don't copy an API
key into commands, files or logs.

Add any keys the app itself needs at runtime as more secrets, and pass them in the
workflow's `env:` block.

### 6. Open a test PR and confirm

Push to a branch in the same repo (not a fork) and open a PR with a ```` ```braintrust ````
block in the description. Then:
- `gh pr checks <number> --watch`: all four jobs should succeed (settings, base, head,
  compare).
- `gh pr view <number> --comments`: the comment shows both branches, per-scorer changes, and
  links to both experiments.
- In the Actions log for **Resolve eval settings**, `source=PR description` confirms the block
  was read.

Don't merge the test PR unless the user asks.

## Troubleshooting

- **Every row errors, or scores 0 on both branches:** the dataset's `input` doesn't match
  what `task()` passes to the app (often a full trace instead of the user's request), or the
  scorers read fields the dataset doesn't have. See Prerequisites.
- **The PR fix shows up as a regression:** `expected` probably holds the app's original
  output copied from traces, not correct answers.

- **"Add the BRAINTRUST_API_KEY secret…"**: the secret or variable is missing, or the PR
  came from a fork. GitHub doesn't give secrets to PRs from forks.
- **The check passes or fails at random.** LLM judges are noisy on small datasets: about 10
  points between identical runs on 10 rows is normal. Raise `trials`, lower `min_score`,
  widen `max_drop`, or add rows.
- **`bt sql` rejects a query** with no segment filter. Add
  `WHERE created > now() - interval N day`, as `ci_config.py` does.
- **Scores show as `init_function-...`.** The eval didn't set `fn.__name__` to the scorer's
  display name. See the template.
- **The base run fails but the head run passes:** the base branch has no eval file, or an
  older one without the env contract. Merge the CI setup to the base branch first, then open
  feature PRs.
- **The two branches use different eval code:** each side runs its own checkout's eval
  file. A PR that changes the eval itself is comparing agent changes and eval changes
  together. Say so in the PR.
