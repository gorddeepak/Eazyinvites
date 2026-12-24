"""Backfill and reconcile availability guards."""

import argparse
import json
import sys

from pymongo.errors import PyMongoError

from app import database, indexes
from app.availability_guards import (
    STALE_GUARD_GRACE_SECONDS,
    backfill_availability_guards,
    guard_migration_complete,
    reconcile_stale_guards,
)


def _print(payload: dict) -> None:
    print(json.dumps(payload, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backfill or reconcile EazyInvites availability guards."
    )
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="remove stale guards instead of running the backfill",
    )
    parser.add_argument(
        "--grace-seconds",
        type=int,
        default=STALE_GUARD_GRACE_SECONDS,
        help="keep recent guards for this many seconds during reconciliation",
    )
    parser.add_argument("--offline", action="store_true", required=True,
                        help="confirm all booking and calendar writers are stopped")
    args = parser.parse_args(argv)

    if args.grace_seconds < 0:
        parser.error("Grace period must be non-negative.")
    database.connect()
    try:
        db = database.get_database()
        if args.reconcile:
            result = reconcile_stale_guards(
                db, grace_seconds=args.grace_seconds
            )
            _print({"reconciliation": result})
            return 0

        indexes.ensure_indexes(db)
        result = backfill_availability_guards(db)
        _print(
            {
                "backfill": result,
                "migration_complete": guard_migration_complete(db),
            }
        )
        return 0 if result["completed"] else 1
    except PyMongoError as exc:
        print(f"Availability guard migration failed: {exc}", file=sys.stderr)
        return 2
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())
