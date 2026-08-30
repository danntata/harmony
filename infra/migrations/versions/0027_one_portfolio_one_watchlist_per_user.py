"""one portfolio and one watchlist per user, enforced in the schema

Revision ID: 0027
Revises: 0026
Create Date: 2026-08-30

`_default_portfolio` and `_default_watchlist` are get-or-create: SELECT by
user_id, and INSERT when nothing comes back. Neither table had a unique
constraint on user_id, so two requests arriving before the first commits both
see nothing and both insert.

That is not theoretical. Four users in this database already have two rows,
and the pairs were created 3.8ms and 3.3ms apart. The consequence is worse than
a duplicate row: holdings then scatter across both portfolios while
`_default_portfolio` returns an arbitrary one via `.limit(1)`, so
`GET /v1/portfolios` silently reports part of a position set as if it were all
of it — on one observed user, 2 of 3 holdings, valued at 100% weight.

No route creates a named portfolio or watchlist; every route operates on "the
default one". One-per-user is the real model, so the database should say so.
The application-side guard lands with this (IntegrityError → re-select), but
the constraint is what actually holds: it is true even when the code is wrong,
which application-level checks on this path have already proven they are not.
"""
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def _merge(table: str, child_specs: list[tuple[str, str, str]]) -> None:
    """Fold every duplicate row into the user's earliest one, then drop it.

    child_specs is (child_table, fk_column, conflict_columns). Each child has a
    key that can collide on merge — holdings UNIQUE(portfolio_id, ticker),
    portfolio_snapshots PK(portfolio_id, snapshot_date), watchlist_items
    PK(watchlist_id, ticker) — so rows are moved only where the survivor does
    not already hold that key, and the leftovers are deleted rather than
    colliding. The survivor is the oldest row, which is the one the racing
    `.limit(1)` lookups have most likely been returning.
    """
    canon = f"""
        SELECT DISTINCT ON (user_id) user_id, id AS keep_id
        FROM {table} ORDER BY user_id, created_at, id
    """
    for child, fk, conflict in child_specs:
        others = conflict.replace(fk, "").strip(", ")
        op.execute(f"""
            WITH canon AS ({canon}),
            dupes AS (
                SELECT t.id AS drop_id, c.keep_id
                FROM {table} t JOIN canon c ON c.user_id = t.user_id
                WHERE t.id <> c.keep_id
            )
            UPDATE {child} ch SET {fk} = d.keep_id
            FROM dupes d
            WHERE ch.{fk} = d.drop_id
              AND NOT EXISTS (
                  SELECT 1 FROM {child} k
                  WHERE k.{fk} = d.keep_id AND k.{others} = ch.{others}
              )
        """)
        # Anything left on a doomed row would have collided with the survivor.
        op.execute(f"""
            WITH canon AS ({canon}),
            dupes AS (
                SELECT t.id AS drop_id FROM {table} t
                JOIN canon c ON c.user_id = t.user_id
                WHERE t.id <> c.keep_id
            )
            DELETE FROM {child} ch USING dupes d WHERE ch.{fk} = d.drop_id
        """)
    op.execute(f"""
        WITH canon AS ({canon})
        DELETE FROM {table} t USING canon c
        WHERE c.user_id = t.user_id AND t.id <> c.keep_id
    """)


def upgrade() -> None:
    _merge("portfolios", [
        ("holdings", "portfolio_id", "portfolio_id, ticker"),
        ("portfolio_snapshots", "portfolio_id", "portfolio_id, snapshot_date"),
    ])
    _merge("watchlists", [
        ("watchlist_items", "watchlist_id", "watchlist_id, ticker"),
    ])

    op.create_unique_constraint("uq_portfolios_user", "portfolios", ["user_id"])
    op.create_unique_constraint("uq_watchlists_user", "watchlists", ["user_id"])


def downgrade() -> None:
    op.drop_constraint("uq_watchlists_user", "watchlists", type_="unique")
    op.drop_constraint("uq_portfolios_user", "portfolios", type_="unique")
