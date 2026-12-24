import json
import os
import sqlite3
import time
from contextlib import contextmanager
from .cricket import BUCKETS, deliver, start, points
from .intelligence import lines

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


def boundary():
    with transaction():
        return latest()["seq"], one("SELECT coalesce(max(id),0) FROM events")[0]


def events_after(cursor, end=None):
    end = end if end is not None else 2**63-1
    return [(r["id"],r["data"]) for r in db.execute(
        "SELECT * FROM events WHERE id>? AND id<=? ORDER BY id LIMIT 256",(cursor,end))]


def deliveries(cursor,end):
    return [(r["seq"],r["data"]) for r in db.execute(
        "SELECT seq,data FROM balls WHERE seq>? AND seq<=? ORDER BY seq LIMIT 100",(cursor,end))]


def snapshot():
    with db:
        db.execute("BEGIN")
        event_id = one("SELECT coalesce(max(id),0) FROM events")[0]
        recent = [json.loads(r[0]) for r in db.execute("SELECT data FROM balls ORDER BY seq DESC LIMIT 36")]
        history = game_history(recent[0]["game"],recent[-1]["seq"])
        chat = [dict(r) for r in db.execute("SELECT c.id,name,text,created FROM chat c JOIN users u ON uid=u.id ORDER BY c.id DESC LIMIT 50")]
        recap = one("SELECT data FROM highlights ORDER BY game DESC,innings DESC LIMIT 1")
        return dict(balls=recent,history=history,eventId=event_id,chat=chat[::-1],leaderboard=board(),
                    summary=json.loads(recap[0]) if recap else None)


def save_commentary(ball):
    with transaction():
        db.execute("UPDATE balls SET data=? WHERE seq=?",(json.dumps(ball),ball["seq"]))
        stream(dict(type="commentary",seq=ball["seq"],commentary=ball["commentary"]))


def save_summary(recap):
    with transaction():
        db.execute("INSERT OR REPLACE INTO highlights VALUES(?,?,?)",(recap["game"],recap["innings"],json.dumps(recap)))
        stream(recap)


def find_user(email):
    return one("SELECT * FROM users WHERE email=?",email)


def create_user(email,name,password):
    try:
        db.execute("INSERT INTO users(email,name,password,role) VALUES(?,?,?,'fan')",(email,name,password))
    except sqlite3.IntegrityError:
        return None
    return find_user(email)


def set_role(email,role):
    return db.execute("UPDATE users SET role=? WHERE email=?",(role,email)).rowcount


def create_session(token,uid,expires):
    db.execute("INSERT INTO sessions VALUES(?,?,?)",(token,uid,expires))


def delete_session(token):
    db.execute("DELETE FROM sessions WHERE hash=?",(token,))


def session_user(token):
    return one("""SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON s.uid=u.id
                  WHERE hash=? AND expires>?""",token,time.time())


def predict(actor,data):
    with transaction():
        target = latest()["next"]
        if any(data.get(k,target[k])!=target[k] for k in target):
            return None
        try:
            db.execute("INSERT INTO bets VALUES(?,?,?,?,?,NULL)",
                       (actor["id"],target["game"],target["innings"],target["over"],data["bucket"]))
        except sqlite3.IntegrityError:
            return None
        return dict(**target,bucket=data["bucket"])


def picks(uid):
    return [dict(r) for r in db.execute(
        "SELECT * FROM bets WHERE uid=? ORDER BY game DESC, innings DESC, over DESC LIMIT 5",(uid,))]


def allow_chat(uid):
    with transaction():
        now=time.time()
        db.execute("DELETE FROM attempts WHERE created<=?",(now-10,))
        if one("SELECT count(*) FROM attempts WHERE uid=?",uid)[0]>=5:
            return False
        db.execute("INSERT INTO attempts VALUES(?,?)",(uid,now))
        return True


def add_chat(actor,text):
    with transaction():
        created = time.time()
        mid = db.execute("INSERT INTO chat(uid,text,created) VALUES(?,?,?)",(actor["id"],text,created)).lastrowid
        msg = dict(type="chat",id=mid,name=actor["name"],text=text,created=created)
        stream(msg)
        return msg


def subscribe(sub):
    db.execute("INSERT OR REPLACE INTO subscriptions VALUES(?,?)",(sub["endpoint"],json.dumps(sub)))


def subscriptions():
    return [json.loads(row["data"]) for row in db.execute("SELECT data FROM subscriptions")]


def unsubscribe(endpoint):
    db.execute("DELETE FROM subscriptions WHERE endpoint=?",(endpoint,))
