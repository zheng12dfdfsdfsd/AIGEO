"""python -m app.worker"""

import asyncio

from app.worker.runner import run

if __name__ == "__main__":
    asyncio.run(run())
