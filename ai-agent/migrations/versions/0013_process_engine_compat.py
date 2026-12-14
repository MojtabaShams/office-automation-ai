"""Compatibility revision for databases stamped at revision ``0013``.

The short-lived process-engine experiment added a group of optional columns to
process definitions, versions and cases.  The feature has been retired, so this
revision is intentionally a no-op: it only keeps revision ``0013`` resolvable
for databases that were already upgraded.  Any columns that were actually
installed are removed by ``0014_remove_process_engine_columns``.
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Nothing to do; the retired experiment is cleaned up in revision 0014."""


def downgrade() -> None:
    """Nothing to undo; revision 0013 no longer changes the schema."""
