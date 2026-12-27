"""Krikbuzz Live. One WebSocket hub per process, backed by MongoDB or local SQLite."""
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import time
import re
from aiohttp import web
from dotenv import load_dotenv
from . import ENV_FILE, FRONTEND

if __name__=="__main__":
    load_dotenv(ENV_FILE)

from . import intelligence as ai
from . import push
from .cricket import BUCKETS
from .database import DB_ERRORS, call, database_hint, mongo, store
from .redis_hub import RedisHub

BODY = web.RequestKey("body",dict) if hasattr(web,"RequestKey") else "body"
LIVE_TASKS = web.AppKey("live_tasks",tuple)
routes = web.RouteTableDef()
reply = web.json_response
clients = {}
tasks = set()
wake = asyncio.Event()
hub = RedisHub(os.getenv("REDIS_URL"),wake)
password_slots = asyncio.Semaphore(4)


def spawn(coro):
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return task


async def enrich(b):
    if ai.KEY:
        line = await ai.commentary(b)
        # The original factual line was already persisted and broadcast by tick.
        if line != b["commentary"]:
            await call(store.save_commentary,dict(b,commentary=line))
            hub.signal()


async def publish_summary(b):
    recap = dict(type="summary",game=b["game"],innings=b["innings"],highlights=await ai.summary(b["score"]))
    await call(store.save_summary,recap)
    hub.signal()


async def advance(force=False):
    local_read=True
    if mongo:
        result = await call(store.tick,force,with_events=True)
        if not result:
            return None
        b,rows = result
        # The transaction has committed. A gap means an earlier chat or peer
        # event must be read from storage first. Never jump over it.
        dispatch(rows,local=True)
        local_read=event_cursor is None or event_cursor<rows[-1][0]
    else:
        b = await call(store.tick,force)
    if b:
        hub.signal(local=local_read)
        if b["score"]["ended"]:
            spawn(publish_summary(b))
        spawn(enrich(b))
        spawn(push.notify(b))
    return b


async def simulator():
    while True:
        try:
            # Sleep until the next delivery is due instead of polling Atlas on every frame.
            last = await call(store.latest)
            interval = 2.35 if mongo else 2.45
            await asyncio.sleep(max(.05,last["created"]+interval-time.time()))
            await advance()
        except DB_ERRORS as err:
            print("Simulator retry",type(err).__name__,flush=True)
            await asyncio.sleep(.5)


event_cursor=None


def dispatch(rows,*,local=False):
    global event_cursor
    if event_cursor is None:
        return
    for event_id,data in rows:
        # A poll can complete after the local commit was already delivered.
        if event_id<=event_cursor:
            continue
        if event_id!=event_cursor+1:
            if local:
                return
            # An outage exceeded event retention. Reconnect from durable history.
            for ws in list(clients):
                clients.pop(ws,None)
                spawn(ws.close(code=1013))
        event_cursor=event_id
        for ws,queue in list(clients.items()):
            if queue.full():
                clients.pop(ws,None)
                spawn(ws.close(code=1013))
            else:
                queue.put_nowait((event_id,data))


async def fanout():
    while True:
        try:
            # Keep a safety poll even when connected. Pub/Sub can miss a message.
            await asyncio.wait_for(wake.wait(),.5 if hub.subscribed else .2)
        except asyncio.TimeoutError:
            pass
        wake.clear()
        try:
            rows = await call(store.events_after,event_cursor)
        except DB_ERRORS:
            await asyncio.sleep(.5)
            continue
        if len(rows)==256:
            wake.set()
        dispatch(rows)


async def lifecycle(app):
    global event_cursor
    event_cursor=None
    if mongo:
        try:
            await call(store.initialize)
        except DB_ERRORS as err:
            if hasattr(store,"client"):
                await call(store.client.close)
            raise RuntimeError(f"MongoDB startup failed ({type(err).__name__}). {database_hint(err)} "
                               "Run python -m backend.manage --check-db.") from None
    if hub.redis is not None:
        spawn(hub.listen())
        spawn(hub.publish())
    if ai.KEY:
        await ai.client.start()
    await advance()
    _,event_cursor = await call(store.boundary)
    app[LIVE_TASKS] = (spawn(simulator()),spawn(fanout()))
    yield
    for task in list(tasks):
        task.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)
    await ai.client.close()
    await hub.close()
    if mongo:
        await call(store.client.close)


def since(req, name="since"):
    value = int(req.query.get(name,"0"))
    if not 0<=value<2**63:
        raise ValueError()
    return value


async def ball_batches(cursor,end):
    while cursor<end:
        rows = await call(store.deliveries,cursor,end)
        if not rows or rows[0][0]!=cursor+1:
            raise RuntimeError("Gap in stored deliveries")
        yield rows
        cursor = rows[-1][0]
        await asyncio.sleep(0)


async def send_ordered(ws,queue,cursor,end,snapshot_id,boundary):
    async for rows in ball_batches(cursor,end):
        for _,data in rows:
            await ws.send_str(data)
    # Fill the snapshot-to-upgrade gap for non-ball messages.
    while snapshot_id is not None and snapshot_id<boundary:
        events=await call(store.events_after,snapshot_id,boundary)
        if not events or events[0][0]!=snapshot_id+1:
            await ws.close(code=1013)
            return
        for snapshot_id,data in events:
            if json.loads(data)["type"]!="ball":
                await ws.send_str(data)
    while True:
        event_id,data=await queue.get()
        if event_id>boundary:
            await ws.send_str(data)


@routes.get("/ws")
async def socket(req):
    cursor = since(req)
    snapshot_id = since(req, "eventId") if "eventId" in req.query else None
    if req.query.get("matchId")!="demo":
        raise web.HTTPNotFound()
    ws = web.WebSocketResponse(heartbeat=25,max_msg_size=4096)
    # Register BEFORE awaiting the remote read. The writer discards queued
    # events covered by the resulting snapshot, so there is no handoff gap.
    queue = clients[ws] = asyncio.Queue(256)
    sender = None
    try:
        end,boundary=await call(store.boundary)
        if cursor>end:
            raise web.HTTPBadRequest(text="Cursor is ahead of the match.")
        await ws.prepare(req)
        sender = asyncio.create_task(send_ordered(ws,queue,cursor,end,snapshot_id,boundary))
        sender.add_done_callback(lambda _: None if ws.closed else spawn(ws.close()))
        async for _ in ws:
            pass
    finally:
        clients.pop(ws,None)
        if sender:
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
    except DB_ERRORS:
        return reply({"error":"Database unavailable. Retry shortly."},status=503)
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


async def user(req):
    header = req.headers.get("Authorization","")
    row = await call(store.session_user,digest(header[7:])) if header.startswith("Bearer ") else None
    if not row:
        raise web.HTTPUnauthorized(text="Sign in to continue.")
    return dict(row)


@routes.post("/api/auth/{action:signup|login}")
async def auth(req):
    email = field(req,"email",254).lower()
    password = field(req,"password",256)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or len(password)<8:
        raise web.HTTPBadRequest(text="Use a valid email and at least 8 password characters.")
    signup = req.match_info["action"]=="signup"
    row = await call(store.find_user,email)
    salt = secrets.token_hex(16) if signup or not row else row["password"].split(":")[0]
    async with password_slots:
        key = await asyncio.to_thread(hashlib.scrypt,password.encode(),salt=bytes.fromhex(salt),
                                      n=32768,r=8,p=3,maxmem=67108864)
    encoded = salt+":"+key.hex()
    if signup:
        name = field(req,"name",32)
        row = await call(store.create_user,email,name,encoded)
        if not row:
            raise web.HTTPConflict(text="Email already registered.")
    elif not row or not hmac.compare_digest(row["password"],encoded):
        raise web.HTTPUnauthorized(text="Email or password incorrect.")
    token = secrets.token_urlsafe(32)
    await call(store.create_session,digest(token),row["id"],time.time()+604800)
    return reply(dict(token=token,user={k:row[k] for k in ("id","name","role","email")}))


@routes.post("/api/auth/logout")
async def logout(req):
    await user(req)
    await call(store.delete_session,digest(req.headers["Authorization"][7:]))
    return reply({"status":"ok"})


@routes.get("/api/health")
async def health(req):
    return reply({"status":"ok"})


@routes.get("/api/ready")
async def ready(req):
    """A host can remove a stalled worker without depending on optional providers."""
    headers={"Cache-Control":"no-store"}
    try:
        latest=await asyncio.wait_for(call(store.latest),timeout=2)
    except (*DB_ERRORS,TimeoutError):
        latest=None
    # Allow two missed simulation intervals before marking a worker unhealthy.
    live=all(not task.done() for task in req.app[LIVE_TASKS])
    if not live or not latest or time.time()-latest["created"]>9:
        return reply({"status":"unavailable"},status=503,headers=headers)
    return reply({"status":"ready"},headers=headers)


@routes.get("/api/matches")
async def matches(req):
    b = await call(store.latest)
    return reply({"matches":[dict(id="demo",name="India vs Australia",seq=b["seq"],score=b["score"],
                                  next=b["next"],status="live")]})


BASE = "/api/matches/demo/"


@routes.get(BASE+"realtime")
async def realtime(req):
    result=hub.status()
    result["ai"]=ai.client.status() if ai.KEY else {"state":"local"}
    if ai.KEY:
        result["ai"]["commentaryMode"]="per_ball" if ai.PER_BALL else "cached"
    return reply(result,headers={"Cache-Control":"no-store"})


@routes.get(BASE+"balls")
async def balls(req):
    cursor = since(req)
    end = (await call(store.boundary))[0]
    response = web.StreamResponse(headers={"Content-Type":"application/json"})
    await response.prepare(req)
    await response.write(b'{"balls":[')
    sep = b""
    async for rows in ball_batches(cursor,end):
        await response.write(sep+b",".join(data.encode() for _,data in rows))
        sep = b","
    await response.write(b"]}")
    return response


@routes.get(BASE+"leaderboard")
async def leaders(req):
    return reply(dict(leaderboard=await call(store.board)))


@routes.get(BASE+"snapshot")
async def snapshot(req):
    result = await call(store.snapshot)
    return reply(dict(**result, pushKey=push.PUBLIC if push.SIGNER else "", ai=bool(ai.KEY)))


@routes.post(BASE+"predictions")
async def predict(req):
    actor = await user(req)
    data = req[BODY]
    bucket = data["bucket"]
    if bucket not in BUCKETS or any(type(data[k])!=int for k in ("innings","over")):
        raise ValueError()
    if "game" in data and type(data["game"])!=int:
        raise ValueError()
    pick = await call(store.predict,actor,data)
    if not pick:
        raise web.HTTPConflict(text="Over locked or already predicted. Pick the next one.")
    return reply(pick)


@routes.get(BASE+"predictions")
async def picks(req):
    actor = await user(req)
    return reply(dict(picks=await call(store.picks,actor["id"])))


@routes.post(BASE+"chat")
async def chat(req):
    actor = await user(req)
    text = field(req,"text",280)
    if not await call(store.allow_chat,actor["id"]):
        raise web.HTTPTooManyRequests(text="Five messages per 10 seconds. Try again shortly.")
    try:
        blocked = await ai.blocked(text)
    except ai.ModerationUnavailable:
        wait = max(5,ai.client.status()["retryAfter"])
        return reply({"error":"Chat check unavailable. Your message was not sent. Try again later."},
                     status=503,headers={"Retry-After":str(wait)})
    if blocked:
        raise web.HTTPUnprocessableEntity(text="Message blocked. Keep chat respectful.")
    msg = await call(store.add_chat,actor,text)
    hub.signal()
    return reply(msg)


@routes.post(BASE+"ask")
async def ask(req):
    question = field(req,"question",240)
    b = await call(store.latest)
    answer,source = await ai.answer_with_source(question,b["score"],b)
    return reply(dict(answer=answer,seq=b["seq"],source=source))


@routes.post(BASE+"push")
async def subscribe(req):
    await user(req)
    sub = req[BODY]
    if not push.SIGNER or not push.valid(sub):
        raise ValueError()
    await call(store.subscribe,dict(endpoint=sub["endpoint"],keys={k:sub["keys"][k] for k in ("auth","p256dh")}))
    return reply(dict(status="ok"))


@routes.post(BASE+"push/unsubscribe")
async def unsubscribe(req):
    await user(req)
    await call(store.unsubscribe,field(req,"endpoint",4096))
    return reply(dict(status="ok"))


@routes.post(BASE+"simulate")
async def simulate(req):
    if (await user(req))["role"]!="admin":
        raise web.HTTPForbidden(text="Admins only.")
    return reply(await advance(True))


@routes.get("/")
async def index(req):
    return web.FileResponse(FRONTEND / "index.html")


async def cache_policy(request,response):
    # Also covers streaming ball history, where headers are sent before return.
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"]="no-store"
    elif request.path in ("/","/sw.js"):
        response.headers["Cache-Control"]="no-cache"


app = web.Application(middlewares=[errors],client_max_size=8192)
app.on_response_prepare.append(cache_policy)
app.cleanup_ctx.append(lifecycle)
app.on_shutdown.append(shutdown)
app.add_routes(routes)
app.router.add_static("/",FRONTEND)
if __name__=="__main__":
    web.run_app(app,host=os.getenv("HOST","0.0.0.0"),port=int(os.getenv("PORT","8000")))
