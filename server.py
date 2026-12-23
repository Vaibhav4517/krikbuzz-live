"""Krikbuzz Live. One asyncio loop per worker, one shared SQLite WAL on a local disk."""
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
import re
from aiohttp import web
from dotenv import load_dotenv
if __name__=="__main__":
    load_dotenv()

import intelligence as ai
import push
from cricket import BUCKETS
from storage import db, one, latest, stream, transaction, tick, board, game_history

BODY = web.RequestKey("body",dict) if hasattr(web,"RequestKey") else "body"
routes = web.RouteTableDef()
reply = web.json_response
clients = {}
tasks = set()
wake = asyncio.Event()
redis = None
password_slots = asyncio.Semaphore(4)


def spawn(coro):
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def signal():
    wake.set()
    if redis:
        spawn(publish())


async def publish():
    try:
        await redis.publish("demo","refresh")
    except Exception:
        pass  # Durable event log is also polled.


async def listen():
    while True:
        try:
            async with redis.pubsub() as sub:
                await sub.subscribe("demo")
                async for _ in sub.listen():
                    wake.set()
        except Exception:
            await asyncio.sleep(2)


async def enrich(b):
    if ai.KEY:
        b["commentary"] = await ai.commentary(b)
        with transaction():
            db.execute("UPDATE balls SET data=? WHERE seq=?",(json.dumps(b),b["seq"]))
            stream(dict(type="commentary",seq=b["seq"],commentary=b["commentary"]))
        signal()
    if b["score"]["ended"]:
        recap = dict(type="summary",game=b["game"],innings=b["innings"],highlights=await ai.summary(b["score"]))
        with transaction():
            db.execute("INSERT OR REPLACE INTO highlights VALUES(?,?,?)",(b["game"],b["innings"],json.dumps(recap)))
            stream(recap)
        signal()


def advance(force=False):
    b = tick(force)
    if b:
        signal()
        spawn(enrich(b))
        spawn(push.notify(b))
    return b


async def simulator():
    while True:
        await asyncio.sleep(.15)
        try:
            advance()
        except sqlite3.Error as err:
            print("Simulator retry",err,flush=True)


def watermark():
    return one("SELECT coalesce(max(id),0) FROM events")[0]


async def fanout(cursor):
    while True:
        try:
            await asyncio.wait_for(wake.wait(),.2)
        except asyncio.TimeoutError:
            pass
        wake.clear()
        for row in db.execute("SELECT * FROM events WHERE id>? ORDER BY id",(cursor,)).fetchall():
            cursor = row["id"]
            for ws,(start,queue) in list(clients.items()):
                if cursor<=start:
                    continue
                if queue.full():
                    clients.pop(ws,None)
                    spawn(ws.close(code=1013))
                else:
                    queue.put_nowait(row["data"])


async def lifecycle(app):
    global redis
    if os.getenv("REDIS_URL"):
        from redis.asyncio import from_url
        redis = from_url(os.environ["REDIS_URL"],socket_connect_timeout=2)
        spawn(listen())
    advance()
    spawn(simulator())
    spawn(fanout(watermark()))
    yield
    for task in list(tasks):
        task.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)
    if redis:
        await redis.aclose()


def since(req, name="since"):
    value = int(req.query.get(name,"0"))
    if not 0<=value<2**63:
        raise ValueError()
    return value


async def send_ordered(ws,queue,cursor,end):
    # Bounded replay batches, then events queued since this socket's snapshot.
    while cursor<end:
        rows = db.execute("SELECT seq,data FROM balls WHERE seq>? AND seq<=? ORDER BY seq LIMIT 100",
                          (cursor,end)).fetchall()
        for row in rows:
            await ws.send_str(row["data"])
            cursor = row["seq"]
        await asyncio.sleep(0)
    while True:
        await ws.send_str(await queue.get())


@routes.get("/ws")
async def socket(req):
    cursor = since(req)
    snapshot_id = since(req, "eventId") if "eventId" in req.query else None
    if cursor>latest()["seq"]:
        raise web.HTTPBadRequest(text="Cursor is ahead of the match.")
    if req.query.get("matchId")!="demo":
        raise web.HTTPNotFound()
    ws = web.WebSocketResponse(heartbeat=25,max_msg_size=4096)
    await ws.prepare(req)
    queue = asyncio.Queue(256)
    with transaction():
        end = latest()["seq"]
        boundary = watermark()
        # Chat and standings can change between the HTTP snapshot and upgrade.
        # Balls have their own durable replay below, so never enqueue them twice.
        if snapshot_id is not None:
            for row in db.execute("SELECT data FROM events WHERE id>? AND id<=? ORDER BY id",
                                  (snapshot_id,boundary)):
                if json.loads(row[0])["type"] != "ball":
                    if queue.full():
                        break
                    queue.put_nowait(row[0])
        if not queue.full():
            clients[ws] = boundary,queue
    if queue.full():
        await ws.close(code=1013)
        return ws
    sender = asyncio.create_task(send_ordered(ws,queue,cursor,end))
    sender.add_done_callback(lambda _: None if ws.closed else spawn(ws.close()))
    try:
        async for _ in ws:
            pass
    finally:
        clients.pop(ws,None)
        sender.cancel()
        await asyncio.gather(sender,return_exceptions=True)
    return ws


async def shutdown(app):
    await asyncio.gather(*(ws.close(code=1001) for ws in list(clients)))


@web.middleware
async def errors(request,handler):
    try:
        if request.method=="POST":
            request[BODY] = await request.json() if request.can_read_body else {}
            if not isinstance(request[BODY],dict):
                raise ValueError()
        return await handler(request)
    except (KeyError,ValueError,TypeError,OverflowError):
        return reply({"error":"Check the request fields."},status=400)
    except web.HTTPException as err:
        return reply({"error":err.text if err.text else err.reason},status=err.status)


def field(req,key,limit):
    value = req[BODY][key]
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError()
    return value if key=="password" else value.strip()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def user(req):
    header = req.headers.get("Authorization","")
    row = one("""SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON s.uid=u.id
                 WHERE hash=? AND expires>?""",digest(header[7:]),time.time())
    if not header.startswith("Bearer ") or not row:
        raise web.HTTPUnauthorized(text="Sign in to continue.")
    return dict(row)


@routes.post("/api/auth/{action:signup|login}")
async def auth(req):
    email = field(req,"email",254).lower()
    password = field(req,"password",256)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or len(password)<8:
        raise web.HTTPBadRequest(text="Use a valid email and at least 8 password characters.")
    signup = req.match_info["action"]=="signup"
    row = one("SELECT * FROM users WHERE email=?",email)
    salt = secrets.token_hex(16) if signup or not row else row["password"].split(":")[0]
    async with password_slots:
        key = await asyncio.to_thread(hashlib.scrypt,password.encode(),salt=bytes.fromhex(salt),
                                      n=32768,r=8,p=3,maxmem=67108864)
    encoded = salt+":"+key.hex()
    if signup:
        name = field(req,"name",32)
        try:
            db.execute("INSERT INTO users(email,name,password,role) VALUES(?,?,?,'fan')",(email,name,encoded))
        except sqlite3.IntegrityError:
            raise web.HTTPConflict(text="Email already registered.")
        row = one("SELECT * FROM users WHERE email=?",email)
    elif not row or not hmac.compare_digest(row["password"],encoded):
        raise web.HTTPUnauthorized(text="Email or password incorrect.")
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),row["id"],time.time()+604800))
    return reply(dict(token=token,user={k:row[k] for k in ("id","name","role","email")}))


@routes.post("/api/auth/logout")
async def logout(req):
    user(req)
    db.execute("DELETE FROM sessions WHERE hash=?",(digest(req.headers["Authorization"][7:]),))
    return reply({"status":"ok"})


@routes.get("/api/health")
async def health(req):
    return reply({"status":"ok"})


@routes.get("/api/matches")
async def matches(req):
    b = latest()
    return reply({"matches":[dict(id="demo",name="India vs Australia",seq=b["seq"],score=b["score"],
                                  next=b["next"],status="live")]})


BASE = "/api/matches/demo/"


@routes.get(BASE+"balls")
async def balls(req):
    cursor = since(req)
    end = latest()["seq"]
    response = web.StreamResponse(headers={"Content-Type":"application/json"})
    await response.prepare(req)
    await response.write(b'{"balls":[')
    sep = b""
    while cursor<end:
        rows = db.execute("SELECT seq,data FROM balls WHERE seq>? AND seq<=? ORDER BY seq LIMIT 100",(cursor,end)).fetchall()
        await response.write(sep+b",".join(row["data"].encode() for row in rows))
        cursor,sep = rows[-1]["seq"],b","
        await asyncio.sleep(0)
    await response.write(b"]}")
    return response


@routes.get(BASE+"leaderboard")
async def leaders(req):
    return reply(dict(leaderboard=board()))


@routes.get(BASE+"snapshot")
async def snapshot(req):
    # One read snapshot ties the game history and side panels to the same watermark.
    with db:
        db.execute("BEGIN")
        event_id = watermark()
        recent = [json.loads(r[0]) for r in db.execute("SELECT data FROM balls ORDER BY seq DESC LIMIT 36")]
        history = game_history(recent[0]["game"],recent[-1]["seq"])
        chat = [dict(r) for r in db.execute("SELECT c.id,name,text,created FROM chat c JOIN users u ON uid=u.id ORDER BY c.id DESC LIMIT 50")]
        recap = one("SELECT data FROM highlights ORDER BY game DESC,innings DESC LIMIT 1")
        leaders = board()
    return reply(dict(balls=recent,history=history,eventId=event_id,chat=chat[::-1],leaderboard=leaders,
                      summary=json.loads(recap[0]) if recap else None,
                      pushKey=push.PUBLIC if push.PRIVATE and push.CONTACT else "",ai=bool(ai.KEY)))


@routes.post(BASE+"predictions")
async def predict(req):
    actor = user(req)
    data = req[BODY]
    bucket = data["bucket"]
    if bucket not in BUCKETS or any(type(data[k])!=int for k in ("innings","over")):
        raise ValueError()
    with transaction():
        target = latest()["next"]
        if any(data.get(k,target[k])!=target[k] for k in target):
            raise web.HTTPConflict(text="Over locked. Pick the next one.")
        try:
            db.execute("INSERT INTO bets VALUES(?,?,?,?,?,NULL)",(actor["id"],target["game"],target["innings"],target["over"],bucket))
        except sqlite3.IntegrityError:
            raise web.HTTPConflict(text="You already predicted this over.")
    return reply(dict(**target,bucket=bucket))


@routes.get(BASE+"predictions")
async def picks(req):
    return reply(dict(picks=[dict(r) for r in db.execute("SELECT * FROM bets WHERE uid=? ORDER BY game DESC, innings DESC, over DESC LIMIT 5",(user(req)["id"],))]))


@routes.post(BASE+"chat")
async def chat(req):
    actor = user(req)
    text = field(req,"text",280)
    uid,now = actor["id"],time.time()
    with transaction():
        db.execute("DELETE FROM attempts WHERE created<=?",(now-10,))
        if one("SELECT count(*) FROM attempts WHERE uid=?",uid)[0]>=5:
            raise web.HTTPTooManyRequests(text="Five messages per 10 seconds. Try again shortly.")
        db.execute("INSERT INTO attempts VALUES(?,?)",(uid,now))
    if await ai.blocked(text):
        raise web.HTTPUnprocessableEntity(text="Message blocked. Keep chat respectful.")
    with transaction():
        created = time.time()
        mid = db.execute("INSERT INTO chat(uid,text,created) VALUES(?,?,?)",(uid,text,created)).lastrowid
        msg = dict(type="chat",id=mid,name=actor["name"],text=text,created=created)
        stream(msg)
    signal()
    return reply(msg)


@routes.post(BASE+"ask")
async def ask(req):
    question = field(req,"question",240)
    b = latest()
    return reply(dict(answer=await ai.answer(question,b["score"],b),seq=b["seq"]))


@routes.post(BASE+"push")
async def subscribe(req):
    user(req)
    sub = req[BODY]
    if not push.PRIVATE or not push.valid(sub):
        raise ValueError()
    db.execute("INSERT OR REPLACE INTO subscriptions VALUES(?,?)",(sub["endpoint"],json.dumps(sub)))
    return reply(dict(status="ok"))


@routes.post(BASE+"simulate")
async def simulate(req):
    if user(req)["role"]!="admin":
        raise web.HTTPForbidden(text="Admins only.")
    return reply(advance(True))


@routes.get("/")
async def index(req):
    return web.FileResponse("public/index.html")


app = web.Application(middlewares=[errors],client_max_size=8192)
app.cleanup_ctx.append(lifecycle)
app.on_shutdown.append(shutdown)
app.add_routes(routes)
app.router.add_static("/","public")
if __name__=="__main__":
    web.run_app(app,host=os.getenv("HOST","0.0.0.0"),port=int(os.getenv("PORT","8000")))
