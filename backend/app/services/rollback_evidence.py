"""Correlate persisted notebook readback with the historical rollback audit row."""
from __future__ import annotations

from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Dict, List


def as_utc(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


class AuditTableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.row.append("".join(self.cell).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, value):
        if self.cell is not None:
            self.cell.append(value)


def cell_source(cell):
    source = cell.get("source", [])
    return "".join(source) if isinstance(source, list) else str(source)


def cell_text(cell):
    text = []
    for output in cell.get("outputs", []):
        value = output.get("text", []) if output.get("output_type") == "stream" else []
        text.append("".join(value) if isinstance(value, list) else str(value))
    return "\n".join(text)


def timing(cell):
    metadata = cell.get("metadata", {}).get("application/vnd.databricks.v1+cell", {})
    start, end = metadata.get("startTime"), metadata.get("finishTime")
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or end < start:
        return None
    if any(output.get("output_type") == "error" for output in cell.get("outputs", [])):
        return None
    return datetime.fromtimestamp(start / 1000, timezone.utc), datetime.fromtimestamp(end / 1000, timezone.utc)


def corroborate_rollbacks(notebook: Dict[str, Any], events: List[Dict[str, Any]], captured_at: str) -> List[Dict[str, Any]]:
    cells = notebook.get("cells", [])
    evidence = []
    for index, restore_cell in enumerate(cells):
        source, restore_text, restore_time = cell_source(restore_cell), cell_text(restore_cell), timing(restore_cell)
        required = ["get_model_version_by_alias", "set_registered_model_alias", "assert str(restored.version) == str(previous)"]
        restored_lines = {line.strip() for line in restore_text.splitlines()}
        if not restore_time or not all(marker in source for marker in required) or "Rollback successful" not in restored_lines:
            continue
        prior_text = "\n".join(cell_text(cell) for cell in cells[:index] if timing(cell) and timing(cell)[1] <= restore_time[0])
        prior_lines = {line.strip() for line in prior_text.splitlines()}
        for audit_cell in cells[index + 1:]:
            audit_time = timing(audit_cell)
            if not audit_time or not 0 <= (audit_time[0] - restore_time[1]).total_seconds() <= 60:
                continue
            parser = AuditTableParser()
            for output in audit_cell.get("outputs", []):
                html = output.get("data", {}).get("text/html", [])
                parser.feed("".join(html) if isinstance(html, list) else str(html))
            if not parser.rows:
                continue
            headers = parser.rows[0]
            displayed = [dict(zip(headers, row)) for row in parser.rows[1:] if len(row) == len(headers)]
            for event in events:
                try:
                    event_time = as_utc(event["event_time"])
                except (KeyError, TypeError, ValueError):
                    continue
                if not audit_time[0] <= event_time <= audit_time[1]:
                    continue
                source_version, target = str(event.get("failed_version")), str(event.get("rollback_target"))
                if f"Active demo version: {source_version}" not in prior_lines or f"Rollback target: {target}" not in prior_lines or f"Restored version: {target}" not in restored_lines:
                    continue
                for row in displayed:
                    if not all(str(event.get(key)) == row.get(key) for key in ("failed_version", "rollback_target", "model_alias", "reason", "status")):
                        continue
                    try:
                        if abs((as_utc(row["event_time"]) - event_time).total_seconds()) > .001:
                            continue
                    except (KeyError, ValueError):
                        continue
                    if str(event.get("status")).upper() != "SUCCESS":
                        continue
                    evidence.append({"event_time": event["event_time"], "from_version": source_version, "to_version": target,
                                     "model_alias": event.get("model_alias"), "reason": event.get("reason"),
                                     "notebook_path": "/PharmaShield-AI/10_model_rollback", "captured_at": captured_at,
                                     "execution_started_at": restore_time[0].isoformat(), "execution_finished_at": restore_time[1].isoformat(),
                                     "audit_started_at": audit_time[0].isoformat(), "audit_finished_at": audit_time[1].isoformat(),
                                     "restored_version_readback": target, "historical_execution_verified": True,
                                     "source": "databricks_workspace_saved_notebook_outputs"})
    return evidence
