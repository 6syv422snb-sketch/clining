"""Хранилище пользователей бота (SQLite)."""

import time

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT,
    first_name    TEXT,
    source        TEXT,
    created_at    REAL NOT NULL,
    pd_consent_at REAL,
    ads_consent   INTEGER,          -- NULL: не спрашивали, 1: да, 0: нет
    ads_consent_at REAL,
    niche         TEXT,
    clients       TEXT,
    step          INTEGER NOT NULL DEFAULT -1,  -- индекс последнего отправленного сообщения прогрева
    next_at       REAL,             -- когда отправить следующее сообщение прогрева
    promo_until   REAL,
    bought        INTEGER NOT NULL DEFAULT 0,
    done_lesson   INTEGER NOT NULL DEFAULT 0,
    blocked       INTEGER NOT NULL DEFAULT 0,
    stopped       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_users_next_at ON users(next_at);
"""


class Storage:
    def __init__(self, path: str):
        self.path = path
        self.db: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.db = await aiosqlite.connect(self.path)
        self.db.row_factory = aiosqlite.Row
        await self.db.executescript(SCHEMA)
        # новые колонки для старых баз: карточка заявки в чате заявок
        for col in ("card_chat INTEGER", "card_msg INTEGER"):
            try:
                await self.db.execute(f"ALTER TABLE users ADD COLUMN {col}")
            except Exception:
                pass  # колонка уже есть
        await self.db.commit()

    async def close(self) -> None:
        if self.db:
            await self.db.close()

    async def get(self, user_id: int) -> aiosqlite.Row | None:
        async with self.db.execute("SELECT * FROM users WHERE id = ?", (user_id,)) as cur:
            return await cur.fetchone()

    async def upsert_start(self, user_id: int, username: str | None, first_name: str | None, source: str | None) -> None:
        await self.db.execute(
            """
            INSERT INTO users (id, username, first_name, source, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                blocked = 0,
                source = COALESCE(users.source, excluded.source)
            """,
            (user_id, username, first_name, source, time.time()),
        )
        await self.db.commit()

    async def update(self, user_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k} = ?" for k in fields)
        await self.db.execute(f"UPDATE users SET {cols} WHERE id = ?", (*fields.values(), user_id))
        await self.db.commit()

    async def delete(self, user_id: int) -> None:
        await self.db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        await self.db.commit()

    async def due(self, now: float, limit: int = 50) -> list[aiosqlite.Row]:
        async with self.db.execute(
            """
            SELECT * FROM users
            WHERE next_at IS NOT NULL AND next_at <= ?
              AND ads_consent = 1 AND bought = 0 AND blocked = 0 AND stopped = 0
            ORDER BY next_at LIMIT ?
            """,
            (now, limit),
        ) as cur:
            return list(await cur.fetchall())

    async def broadcast_targets(self) -> list[int]:
        async with self.db.execute(
            "SELECT id FROM users WHERE ads_consent = 1 AND blocked = 0 AND stopped = 0"
        ) as cur:
            return [r["id"] for r in await cur.fetchall()]

    async def stats(self) -> dict:
        q = {
            "Всего нажали /start": "SELECT COUNT(*) FROM users",
            "Дали согласие на ПД": "SELECT COUNT(*) FROM users WHERE pd_consent_at IS NOT NULL",
            "Согласны на рассылку": "SELECT COUNT(*) FROM users WHERE ads_consent = 1",
            "Дошли до предложения": "SELECT COUNT(*) FROM users WHERE promo_until IS NOT NULL",
            "Отметили «Я уже купила»": "SELECT COUNT(*) FROM users WHERE bought = 1",
            "Сделали мини-урок": "SELECT COUNT(*) FROM users WHERE done_lesson = 1",
            "Отписались /stop": "SELECT COUNT(*) FROM users WHERE stopped = 1",
            "Заблокировали бота": "SELECT COUNT(*) FROM users WHERE blocked = 1",
        }
        out = {}
        for label, sql in q.items():
            async with self.db.execute(sql) as cur:
                out[label] = (await cur.fetchone())[0]
        return out

    async def group_counts(self, column: str) -> list[tuple[str, int]]:
        assert column in {"niche", "clients", "source"}
        async with self.db.execute(
            f"SELECT COALESCE({column}, '—') AS k, COUNT(*) AS n FROM users GROUP BY k ORDER BY n DESC"
        ) as cur:
            return [(r["k"], r["n"]) for r in await cur.fetchall()]
