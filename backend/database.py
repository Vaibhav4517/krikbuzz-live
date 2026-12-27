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


def database_hint(error):
    """Return an actionable message without printing connection strings or hosts."""
    message=str(error).lower()
    if "certificate_verify_failed" in message:
        return "Check the server clock and trusted CA certificates."
    if "tlsv1_alert_internal_error" in message or "ssl handshake" in message:
        return ("Atlas TLS handshake failed. Check the host's outbound IP against "
                "the Atlas IP access list, cluster status and network policy.")
    if getattr(error,"code",None)==18 or "authentication failed" in message:
        return "Verify the Atlas database user's password and URI encoding."
    if getattr(error,"code",None)==13:
        return "Check the database user's read/write permissions for MONGODB_DB."
    return "Check database connectivity, credentials and permissions."


async def call(fn, *args, **kwargs):
    if mongo:
        # One complete transaction per worker thread. SQLite runs on its owner thread.
        return await asyncio.to_thread(fn, *args, **kwargs)
    return fn(*args, **kwargs)
