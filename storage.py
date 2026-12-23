import json
import os
import sqlite3
import time
from contextlib import contextmanager
from cricket import BUCKETS, deliver, start, points
from intelligence import lines

db = sqlite3.connect(os.getenv("DATABASE","match.sqlite"),isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript("""
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,name TEXT,password TEXT,role TEXT);
CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,uid INTEGER REFERENCES users,expires REAL);
CREATE TABLE IF NOT EXISTS balls(seq INTEGER PRIMARY KEY,created REAL,data TEXT);
CREATE TABLE IF NOT EXISTS bets(uid INTEGER REFERENCES users,game INT,innings INT,over INT,bucket TEXT,points INT,
 PRIMARY KEY(uid,game,innings,over));
CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY,uid INTEGER REFERENCES users,text TEXT,created REAL);
CREATE TABLE IF NOT EXISTS attempts(uid INT,created REAL);
CREATE TABLE IF NOT EXISTS highlights(game INT, innings INT,data TEXT,PRIMARY KEY(game,innings));
CREATE TABLE IF NOT EXISTS subscriptions(endpoint TEXT PRIMARY KEY,data TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,data TEXT);
CREATE INDEX IF NOT EXISTS pending_over ON bets(game,innings,over) WHERE points IS NULL;
""")


@contextmanager
def transaction():
    # Never await inside a transaction. Both processes serialize on this write lock.
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def one(sql,*args):
    return db.execute(sql,args).fetchone()


def latest():
    row = one("SELECT data FROM balls ORDER BY seq DESC LIMIT 1")
    return json.loads(row[0]) if row else None


def game_history(game, before):
    """Scan only the current game, newest first. Avoid repeating score snapshots."""
    events = []
    for row in db.execute("SELECT data FROM balls WHERE seq < ? ORDER BY seq DESC",(before,)):
        b = json.loads(row[0])
        if b["game"] != game:
            break
        events.append({k:v for k,v in b.items() if k not in ("score","next","deliveries")})
    return events


def stream(message):
    db.execute("INSERT INTO events(data) VALUES(?)",(json.dumps(message),))


def board():
    return [dict(r) for r in db.execute("""SELECT u.id,u.name,sum(b.points) points,
        count(*) predictions FROM bets b JOIN users u ON u.id=b.uid
        WHERE points IS NOT NULL GROUP BY uid ORDER BY points DESC,u.id LIMIT 100""")]


def tick(force=False):
    with transaction():
        now = time.time()
        last = latest()
        if last and not force and now-last["created"] < 2.45:
            return
        b = deliver(last["score"] if last else start(),last["seq"]+1 if last else 1)
        b.update(created=now,commentary=lines(b)["play"])
        db.execute("INSERT INTO balls VALUES(?,?,?)",(b["seq"],now,json.dumps(b)))
        stream(b)
        if b["closed"]:
            key = b["game"],b["innings"],b["over"]
            for bucket in BUCKETS:
                db.execute("""UPDATE bets SET points=? WHERE (game,innings,over)=(?,?,?)
                              AND bucket=? AND points IS NULL""",
                           (points(bucket,b["overRuns"]),*key,bucket))
            stream(dict(type="leaderboard",leaderboard=board()))
        if b["seq"]%100==0:
            db.execute("DELETE FROM events WHERE id < (SELECT max(id)-2000 FROM events)")
            db.execute("DELETE FROM sessions WHERE expires < ?",(now,))
        return b
