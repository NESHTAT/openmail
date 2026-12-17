"""Local operator report. No API endpoint or message data."""

import json
from time import time

from sqlalchemy import func, select

from .db import accounts, engine, users
from .intelligence import provider


def report():
    with engine.connect() as c:
        counts = c.execute(select(accounts.c.state, func.count()).group_by(accounts.c.state))
        return {
            "users": c.scalar(select(func.count()).select_from(users)),
            "connectors": dict(counts.tuples().all()),
            "due": c.scalar(
                select(func.count())
                .select_from(accounts)
                .where(accounts.c.host != "", accounts.c.due <= int(time()))
            ),
            "ai_configured": all(provider().values()),
        }


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False))
