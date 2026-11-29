"""Upgrade an existing database and backfill each user's last activity."""

import asyncio

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from rusnipez.db.session import MIGRATIONS, migrate


def test_last_activity_backfill_uses_newest_watch_or_alert_action(database_url):
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.downgrade(config, "0005")

    async def seed():
        engine = create_async_engine(database_url)
        try:
            async with engine.begin() as connection:
                await connection.execute(text("TRUNCATE users, openings RESTART IDENTITY CASCADE"))
                await connection.execute(
                    text(
                        "INSERT INTO terms (code, name) VALUES ('12027', 'Spring')"
                        " ON CONFLICT DO NOTHING"
                    )
                )
                for statement in (
                    "INSERT INTO users (id) VALUES (1), (2), (3)",
                    """INSERT INTO watches (id, user_id, term, index, created_at) VALUES
                        (1, 1, '12027', '10001', '2026-11-01Z'),
                        (2, 1, '12027', '10002', '2026-11-03Z'),
                        (3, 2, '12027', '10001', '2026-11-02Z')""",
                    "INSERT INTO openings (id, term, index, opened_at)"
                    " VALUES (1, '12027', '10001', '2026-11-04Z')",
                    "INSERT INTO alerts (watch_id, opening_id, action, acted_at)"
                    " VALUES (3, 1, 'snoozed', '2026-11-05Z')",
                ):
                    await connection.execute(text(statement))
        finally:
            await engine.dispose()

    try:
        asyncio.run(seed())
    finally:
        migrate(database_url)

    async def read():
        engine = create_async_engine(database_url)
        try:
            async with engine.connect() as connection:
                rows = await connection.execute(text("SELECT id, last_active_at FROM users"))
                return dict(rows.all())
        finally:
            await engine.dispose()

    active = asyncio.run(read())
    assert active[1].isoformat() == "2026-11-03T00:00:00+00:00"
    assert active[2].isoformat() == "2026-11-05T00:00:00+00:00"
    assert active[3] is None
