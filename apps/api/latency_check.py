import asyncio
import time

from sqlalchemy import text

import app.models  # noqa: F401
from app.core.db import get_engine


async def main() -> None:
    engine = get_engine()
    start = time.perf_counter()
    async with engine.connect() as connection:
        print("connect:", round((time.perf_counter() - start) * 1000), "ms")
        for i in range(5):
            start = time.perf_counter()
            await connection.execute(text("SELECT 1"))
            print(f"query {i + 1}:", round((time.perf_counter() - start) * 1000), "ms")


asyncio.run(main())
