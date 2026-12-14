"""Remove the retired process-engine columns and clean affected JSON payloads.

The feature that introduced these columns has been fully removed from the
application.  Databases that were upgraded while it existed still carry the
extra columns, so this revision drops them if present and strips the matching
keys from stored process JSON.  Fresh databases go through revision ``0013``
as a no-op, so the same upgrade path is safe for both cases.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Columns that the retired feature added to definitions and version snapshots.
DEFINITION_COLUMNS = (
    "bpmn_xml",
    "bpmn_json",
    "process_key",
    "deployment_id",
    "execution_mode",
)
VERSION_COLUMNS = DEFINITION_COLUMNS
CASE_COLUMNS = (
    "engine",
    "bpmn_instance_id",
    "bpmn_state",
    "current_task_id",
)

#: Indexes that must disappear together with their columns.
INDEXES = (
    ("ix_process_definitions_process_key", "process_definitions"),
    ("ix_process_definitions_execution_mode", "process_definitions"),
    ("ix_process_cases_engine", "process_cases"),
    ("ix_process_cases_bpmn_instance_id", "process_cases"),
)

#: JSON keys written by the retired feature.  They are ignored by the current
#: normalizers, but removing them keeps stored payloads identical to the
#: pre-feature format.
RETIRED_KEYS = ("executionMode", "processKey", "bpmnXml", "bpmnJson", "deploymentId")


def _table_columns(bind: sa.Connection, table_name: str) -> set[str]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return set()
    return {column["name"] for column in inspector.get_columns(table_name)}


def _table_indexes(bind: sa.Connection, table_name: str) -> set[str]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return set()
    return {index["name"] for index in inspector.get_indexes(table_name)}


def _strip_retired_keys(
    bind: sa.Connection,
    table_name: str,
    column_name: str,
    keys: Iterable[str],
) -> None:
    """Remove retired keys from a JSON/JSONB column without dialect-specific SQL."""
    if column_name not in _table_columns(bind, table_name):
        return

    metadata = sa.MetaData()
    table = sa.Table(table_name, metadata, autoload_with=bind)
    if column_name not in table.c:
        return

    rows = bind.execute(sa.select(table.c.id, table.c[column_name])).fetchall()
    wanted = tuple(keys)
    for row_id, raw in rows:
        if raw is None:
            continue
        payload: Any = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(payload, dict):
            continue
        changed = False
        for key in wanted:
            if key in payload:
                payload.pop(key, None)
                changed = True
        if changed:
            bind.execute(
                table.update()
                .where(table.c.id == row_id)
                .values({column_name: payload})
            )


def _drop_columns(table_name: str, columns: Sequence[str]) -> None:
    bind = op.get_bind()
    existing = _table_columns(bind, table_name)
    targets = [column for column in columns if column in existing]
    if not targets:
        return
    with op.batch_alter_table(table_name) as batch:
        for column in targets:
            batch.drop_column(column)


def upgrade() -> None:
    bind = op.get_bind()

    # Stored process documents must become byte-for-byte compatible with the
    # simple stage format before the supporting columns disappear.
    for table_name, column_name in (
        ("process_definitions", "draft_json"),
        ("process_definitions", "published_json"),
        ("process_versions", "snapshot"),
    ):
        _strip_retired_keys(bind, table_name, column_name, RETIRED_KEYS)

    # Cases that were started by the retired engine fall back to the legacy
    # stage state machine.  Their stage data is left untouched.
    if "engine" in _table_columns(bind, "process_cases"):
        bind.execute(
            sa.text(
                "UPDATE process_cases "
                "SET engine = 'legacy', bpmn_instance_id = NULL, "
                "bpmn_state = NULL, current_task_id = NULL "
                "WHERE engine != 'legacy'"
            )
        )

    for index_name, table_name in INDEXES:
        if index_name in _table_indexes(bind, table_name):
            op.drop_index(index_name, table_name=table_name)

    _drop_columns("process_cases", CASE_COLUMNS)
    _drop_columns("process_versions", VERSION_COLUMNS)
    _drop_columns("process_definitions", DEFINITION_COLUMNS)


def downgrade() -> None:
    """The retired columns are intentionally not recreated."""
