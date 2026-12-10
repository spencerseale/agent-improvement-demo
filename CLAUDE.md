# CLAUDE.md

Workshop repo that introduces Braintrust. A marimo notebook (`workshop.py`) defines a small
tool-using concierge agent, traces it with the Braintrust SDK, and seeds a project with traces.
The resort data the agent serves lives in `data/resort.json`.
Attendees then turn a Patterns finding into a dataset and run evals on it
(`evals/eval_patterns.py`), then run those evals on every pull request.

**CI/CD (PR evals):** follow `.claude/skills/braintrust-pr-evals/SKILL.md` for anything about
the PR eval workflow, whether changing it here or setting it up in another repo. This repo's
`.github/workflows/evals.yml`, `evals/ci_config.py` and `evals/compare.py` are that skill's
setup, with `EVAL_FILE=evals/eval_patterns.py` and `EVAL_DATASET_PREFIX=pattern-`.

## Use the `bt` CLI for Braintrust

For anything that reads or changes Braintrust state (projects, logs, traces, spans, SQL,
experiments, datasets, prompts, scorers, evals), use the `bt` CLI. Don't call the REST API
directly with `curl` or write one-off SDK scripts for it. The SDK is for the app code itself
(tracing, `Eval`).

- Check auth and context first: `bt status`. If it fails, ask the user to run `bt login`.
- Add `--json` to any output you will parse. Table output can hide data: `shape => 'summary'`
  queries come back as blank rows unless you pass `--json`.
- Run `bt --help` and `bt <command> --help` for syntax instead of guessing flags.
- Common commands:
  - `bt projects list --json` (look up a project's ID by name)
  - `bt view logs -p <project>`
  - `bt view trace --object-ref project_logs:<project-id> --trace-id <root-span-id>`
  - `bt view span --object-ref project_logs:<project-id> --id <row-id>`
  - `bt sql "<query>"`
  - `bt eval <file>`
- `bt sql` rejects queries with no segment filter. Add `WHERE created > now() - interval 1 hour`
  (or filter on `root_span_id` / `id`). Use `is_root = true` to get one row per trace, and
  `project_logs('<id>', shape => 'summary')` for trace-level totals such as `metrics.estimated_cost`.
- Never delete or overwrite a project, experiment or dataset you didn't create in this session
  without asking. Throwaway test projects should have obvious names and be deleted with
  `bt projects delete <name> --force` once you're done.

## Filling in `expected` for an eval dataset

Attendees build datasets from Patterns findings (notebook section 4). Rows have the guest's
question in `input` and no `expected`. When asked to fill in `expected`:

1. Use the project named in the request. If none is named, use the notebook's:
   `uv run python -c "import workshop; print(workshop.PROJECT_NAME)"`. Never fall back to the
   `bt status` default project: every attendee has their own project, and dataset names repeat
   across them.
2. Fetch the rows: `bt datasets view <dataset> -p <project> --json --full --all-rows`.
3. For each row, work out the correct answer from `data/resort.json`, the resort's source of
   truth, and the concierge's scope in `SYSTEM_PROMPT` in `workshop.py`. Read the JSON directly.
   Don't run the agent or its tools to get answers: these rows exist because the agent got them
   wrong. `metadata.original_answer` and `metadata.original_tool_calls` show that behavior; they
   are not ground truth.
4. Set `expected` to JSON with exactly three keys:
   - `"must_include"`: names or values every correct reply has to state. Examples: the rides
     asked about in a "can they ride X or Y" question, a closing time, a check-in date.
   - `"any_of"`: when the guest wants a recommendation, every option in the data that meets all
     of their constraints. A correct reply names at least one. List them all; don't trim.
     Use `[]` when nothing matches, or when the question isn't a recommendation.
   - `"answer"`: a 2-4 sentence reference reply in the voice of `SYSTEM_PROMPT`. If nothing
     matches, say so and offer the closest alternatives from the data.
   Map everyday words to the data's values ("burgers" → american, "barbecue" → bbq,
   "pizza" → italian, "kids"/"family" → `kid_friendly`). Words the data can't check
   ("nice", "date night", "lunch", "near the park") don't narrow `any_of`; at most they decide
   which option `answer` leads with. Don't invent facts the data doesn't have.
5. Write `[{"id": ..., "expected": {...}}, ...]` to a temp file and run
   `bt datasets update <dataset> -p <project> --file <file>`. Send only `id` and `expected`:
   that leaves `input` and `metadata` untouched. Use the row `id`s exactly as fetched; an
   unknown `id` creates a new row. If rows already have an `expected` object, the update merges
   keys into it: overwrite all three keys, and to drop old keys, first set `expected` to `""`
   in a separate update, then write the new objects.
6. Confirm with `bt sql` rather than `bt datasets view`, which can show stale rows right after a
   write: get the dataset id from `bt datasets list -p <project> --json`, then
   `bt sql "SELECT id, expected FROM dataset('<dataset-id>') LIMIT 100" --json`. Then report any
   rows where the request was ambiguous so the user can review them.

## Fixing the agent when an eval fails

Attendees run `evals/eval_patterns.py` from notebook section 6. Each run is an experiment in
their project. When asked why rows fail in an experiment:

1. Pick the project as in step 1 above. Get the experiment id:
   `bt experiments list -p <project> --json`.
2. Find the failing rows:
   `bt sql "SELECT root_span_id, input, output, expected, scores FROM experiment('<experiment-id>', shape => 'summary') WHERE created > now() - interval 30 day" --json`.
   A row fails when any score is below 1.
3. For each failing row, read its trace:
   `bt view trace --json --object-ref experiment:<experiment-id> --trace-id <root_span_id>`.
   Compare what the model asked each tool for (tool span `input`) with what the tool returned
   (`output`), and both with `data/resort.json`. Also read the judge's rationale in the scorer
   span's `output.metadata.rationale`.
4. Work out the root cause in `workshop.py` and fix it there with the smallest change that fixes
   it. Fix the cause, not the symptom: don't edit the dataset, `expected`, the scorers or
   `data/resort.json`, and don't special-case particular questions.
5. Lint with `uv run marimo check workshop.py`. Don't run the eval yourself; the user reruns it
   from the notebook so they can compare runs.
6. Report the root cause, the fix, the rows it should fix, and any failures that look like a
   separate issue (for example, the judge disagreeing over wording), so the user can decide
   what to do about them.

## Running things

- Python and dependencies are managed with `uv`. Install with `uv sync`, start the notebook with
  `uv run marimo edit --watch workshop.py`, and run scripts with `uv run python <script>`.
- Lint the notebook after edits: `uv run marimo check workshop.py`.
- The notebook can be imported and run headless:
  `from workshop import app; _, defs = app.run()` gives you `defs["guest_request"]`,
  `defs["seed_traces"]` and so on. Set `BRAINTRUST_PROJECT=<throwaway-name>` when you do this,
  so test traces don't land in the user's workshop project.

## Conventions

- Config lives at the top of the notebook's setup cell (`PARTICIPANT`, `PROJECT_NAME`, `MODEL`,
  seeding settings).
- Environment: values in `.env` override the shell. Keys that are blank or missing in `.env` fall
  back to the shell. `.env` is git-ignored; `.env.example` is the template.
- The model is called through the Braintrust gateway (`BRAINTRUST_GATEWAY_URL`, default
  `https://gateway.braintrust.dev`), using `BRAINTRUST_API_KEY` as the API key. No Anthropic key
  is needed locally.
- Every trace's root span is `guest_request`. Always go through `guest_request()` (seeding, the
  notebook's Ask cell, and evals) rather than calling `concierge_agent()` directly.
- Patterns → datasets: `pipelines/patterns.py` reads a project's Patterns
  (`project_patterns('<project-id>')`) and turns one into a source filter: the Pattern's
  `evidence.frequency.affected_filter` if it has one, otherwise its `evidence.root_span_ids`.
  `pipelines/pattern_to_dataset.py` is a generic `DatasetPipeline` driven by `PATTERN_ID`
  (full ID or 8-char prefix). Never hardcode a Pattern name or ID: they differ per attendee
  and discovery can rename them. Pattern filters can trip `bt sql`'s strict linter; pass
  `--force-ignore-linter` for ad-hoc counts.
- marimo rules: each global name may be defined in only one cell, and names starting with `_`
  are private to their cell. Anything that calls the model or logs traces must sit behind a
  `mo.ui.run_button`, because marimo runs every cell when the notebook opens.
