"""Audit managed uploads older than one day. Pause listing writes before --apply."""

import argparse
from datetime import datetime, timedelta, timezone

from app import database
from app.uploads import delete_image_if_unused, image_in_use


def cleanup(db, *, apply=False):
    cutoff = datetime.now(timezone.utc) - timedelta(days=1)
    failed = 0
    for asset in db.uploads.find({"created_at": {"$lt": cutoff}}):
        if image_in_use(db, asset["_id"]):
            continue
        print("Unreferenced upload", asset["_id"])
        photo = {"filename": asset["_id"], "url": asset["url"]}
        if apply and not delete_image_if_unused(db, photo, asset["owner_id"]):
            failed += 1
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete unreferenced uploads")
    args = parser.parse_args()
    database.connect()
    try:
        raise SystemExit(1 if cleanup(database.get_database(), apply=args.apply) else 0)
    finally:
        database.close()
