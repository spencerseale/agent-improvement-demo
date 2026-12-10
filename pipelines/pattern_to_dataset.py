"""Dataset pipeline: turn a Patterns finding's evidence into an eval dataset.

Works for any attendee's project and any Pattern: pass the Pattern's ID (or its first
8 characters) in PATTERN_ID. The project comes from the notebook's config.

    PATTERN_ID=<id> uv run bt datasets pipeline run pipelines/pattern_to_dataset.py \
        --window 30d --limit 10

The dataset is named after the Pattern unless you pass --target-dataset <name>.

Each affected trace becomes one dataset row: the guest's question as `input`, plus the
Pattern and the original answer in `metadata`. Re-running is safe: rows are keyed by the
source trace, so they update instead of duplicating.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from braintrust import DatasetPipeline

import workshop  # loads .env and the notebook's PARTICIPANT / PROJECT_NAME
from pipelines.patterns import dataset_name, get_pattern, source_filter

PROJECT = os.environ.get("BRAINTRUST_PROJECT") or workshop.PROJECT_NAME
PATTERN_ID = os.environ.get("PATTERN_ID")
if not PATTERN_ID:
    sys.exit("Set PATTERN_ID to the Pattern you want (its ID or first 8 characters).")

PATTERN = get_pattern(PROJECT, PATTERN_ID)
DATASET = dataset_name(PATTERN)  # override with --target-dataset


async def to_row(trace=None, **_):
    spans = await trace.get_spans()
    root = next((s for s in spans if not s.span_parents), None)
    if root is None or not root.input:
        return None
    tool_calls = [
        {"tool": s.span_attributes.get("name"), "input": s.input, "output": s.output}
        for s in spans
        if (s.span_attributes or {}).get("type") == "tool"
    ]
    root_metadata = root.metadata or {}
    return {
        "input": root.input,
        "metadata": {
            "pattern_id": PATTERN["id"],
            "pattern_name": PATTERN["name"],
            "pattern_description": PATTERN["description"],
            "pattern_next_step": PATTERN["recommended_next_step"],
            "source_trace_id": trace.get_configuration()["root_span_id"],
            "original_answer": root.output,
            "original_tool_calls": tool_calls,
            "category": root_metadata.get("category"),
            "party_type": root_metadata.get("party_type"),
            "channel": root_metadata.get("channel"),
        },
    }


DatasetPipeline(
    name="pattern-evidence",
    source={"project_name": PROJECT, "filter": source_filter(PATTERN), "scope": "trace"},
    transform=to_row,
    target={"project_name": PROJECT, "dataset_name": DATASET},
)
