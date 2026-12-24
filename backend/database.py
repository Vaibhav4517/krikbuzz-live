"""Use the explicitly configured database. Never redirect failed Atlas writes to SQLite."""
import asyncio
import os
import sqlite3

mongo = bool(os.getenv("MONGODB_URI"))
if mongo:
    from .mongo_store import MongoStore
    from pymongo.errors import PyMongoError
    store = MongoStore()
    DB_ERRORS = (PyMongoError,)
else:
    from . import storage as store
    DB_ERRORS = (sqlite3.Error,)


async def call(fn, *args):
    if mongo:
        # One complete transaction per worker thread. SQLite runs on its owner thread.
        return await asyncio.to_thread(fn, *args)
    return fn(*args)
