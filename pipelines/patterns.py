"""Read a project's Patterns findings with the bt CLI.

Each attendee's Patterns have different names and IDs, so nothing here is hardcoded:
we list whatever Patterns exist in the project and turn the selected one's evidence
into a SQL filter that a dataset pipeline can use as its source.
"""

import json
import re
import subprocess

# Patterns look back over recent traffic; match that when pulling evidence.
LOOKBACK_DAYS = 30
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _bt_json(*args: str) -> dict | list:
    result = subprocess.run(["bt", *args, "--json"], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"`bt {' '.join(args[:2])}` failed: {result.stderr.strip() or result.stdout.strip()}")
    return json.loads(result.stdout)


def _sql(query: str, ignore_lint: bool = False) -> list[dict]:
    # Pattern filters can use expressions (e.g. json_array_length) that bt's strict SQL
    # linter rejects as unindexed. That's fine at workshop scale, so allow opting out.
    args = ["sql", query] + (["--force-ignore-linter"] if ignore_lint else [])
    return _bt_json(*args)["data"]


def project_id(project_name: str) -> str:
    for project in _bt_json("projects", "list"):
        if project["name"] == project_name:
            return project["id"]
    raise RuntimeError(f"No Braintrust project named '{project_name}'. Seed traces first.")


def list_patterns(project_name: str) -> list[dict]:
    """Return the project's active Patterns, most severe first."""
    pid = project_id(project_name)
    rows = _sql(f"SELECT id, data FROM project_patterns('{pid}') LIMIT 200")
    patterns = []
    for row in rows:
        data = row.get("data") or {}
        if data.get("status", "active") != "active":
            continue
        evidence = data.get("evidence") or {}
        frequency = evidence.get("frequency") or {}
        patterns.append({
            "id": row["id"],
            "name": data.get("name", "(unnamed)"),
            "severity": data.get("severity") or "",
            "category": ", ".join(data.get("category") or []),
            "description": data.get("description") or "",
            "recommended_next_step": data.get("recommended_next_step") or "",
            "affected_filter": frequency.get("affected_filter") or "",
            "root_span_ids": evidence.get("root_span_ids") or [],
            "project_id": pid,
        })
    patterns.sort(key=lambda p: (SEVERITY_ORDER.get(p["severity"], 9), p["name"]))
    return patterns


def get_pattern(project_name: str, pattern_id: str) -> dict:
    """Find a Pattern by full ID or ID prefix (the first 8 characters are enough)."""
    matches = [p for p in list_patterns(project_name) if p["id"].startswith(pattern_id.strip())]
    if len(matches) != 1:
        found = "no Pattern" if not matches else f"{len(matches)} Patterns"
        raise RuntimeError(f"'{pattern_id}' matches {found} in {project_name}.")
    return matches[0]


def source_filter(pattern: dict) -> str:
    """SQL filter selecting the Pattern's affected traces.

    Prefer the Pattern's own affected-trace filter (it covers every matching trace).
    Some Patterns only carry a handful of example traces; fall back to those.
    """
    if pattern["affected_filter"]:
        return f"({pattern['affected_filter']})"
    ids = ", ".join(f"'{rid}'" for rid in pattern["root_span_ids"])
    return f"root_span_id IN ({ids})"


def evidence_kind(pattern: dict) -> str:
    return "all affected traces" if pattern["affected_filter"] else "example traces"


def count_traces(pattern: dict) -> int:
    rows = _sql(
        f"SELECT count(distinct root_span_id) AS n FROM project_logs('{pattern['project_id']}') "
        f"WHERE created > now() - interval {LOOKBACK_DAYS} day AND {source_filter(pattern)}",
        ignore_lint=True,
    )
    return int(rows[0]["n"]) if rows else 0


def dataset_name(pattern: dict) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", pattern["name"].lower()).strip("-")
    return f"pattern-{slug[:60].rstrip('-')}"
