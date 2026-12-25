"""Verify two API workers, cross-worker chat, ordered balls and restart recovery."""
import argparse
import asyncio
import os
import sys
import tempfile
import uuid
from pathlib import Path
from aiohttp import ClientSession
from dotenv import dotenv_values


async def run(directory,redis_url=""):
    ports = [9124,9125]
    uri = os.getenv("TEST_MONGODB_URI","")
    database = "kb_c_"+uuid.uuid4().hex
    async def start(port):
        env = dict(os.environ,HOST="127.0.0.1",PORT=str(port),DATABASE=directory+"/match.sqlite",
                   MONGODB_URI=uri,MONGODB_DB=database,GEMINI_API_KEY="",LLM_API_KEY="",
                   VAPID_PRIVATE_KEY="",REDIS_URL=redis_url,REDIS_CHANNEL=database)
        proc = await asyncio.create_subprocess_exec(sys.executable,"-m","backend.server",env=env)
        async with ClientSession() as client:
            for _ in range(300):
                try:
                    async with client.get(f"http://127.0.0.1:{port}/api/health") as response:
                        if response.status==200:
                            return proc
                except OSError:
                    pass
                await asyncio.sleep(.1)
        if proc.returncode is None:
            proc.terminate()
        await proc.wait()
        raise RuntimeError("Test server failed to start")

    workers = []
    try:
        for port in ports:
            workers.append(await start(port))
        async with ClientSession() as client:
            async def connect(port,seq):
                return await client.ws_connect(f"http://127.0.0.1:{port}/ws?matchId=demo&since={seq}")

            async def event(ws,kind):
                while True:
                    b = await ws.receive_json(timeout=3.5)
                    if b["type"]==kind:
                        return b

            async def ball(ws):
                return await event(ws,"ball")

            async def status(port):
                async with client.get(f"http://127.0.0.1:{port}/api/matches/demo/realtime") as response:
                    response.raise_for_status()
                    return await response.json()

            async def wait_for_redis(port,minimum=0):
                for _ in range(50):
                    state=await status(port)
                    if state["transport"]=="redis" and state["received"]>=minimum:
                        return state
                    await asyncio.sleep(.1)
                raise AssertionError(f"Worker {port} did not receive Redis updates: {state}")

            if redis_url:
                await asyncio.gather(*(wait_for_redis(port) for port in ports))
            a,b = [await connect(p,0) for p in ports]
            first,second = await asyncio.gather(ball(a),ball(b))
            assert first==second
            x,y = await asyncio.gather(ball(a),ball(b))
            assert x==y and x["seq"]==first["seq"]+1 and 2.3<=x["created"]-first["created"]<=3
            if redis_url:
                # Polling alone would also deliver the WebSocket message.
                # Require the opposite worker's Redis receive counter to advance.
                user=dict(email="cluster@example.org",password="cluster-test",name="Cluster fan")
                async with client.post(f"http://127.0.0.1:{ports[0]}/api/auth/signup",json=user) as r:
                    r.raise_for_status()
                    token=(await r.json())["token"]
                for source,target in (ports,ports[::-1]):
                    previous=await status(target)
                    async with client.post(f"http://127.0.0.1:{source}/api/matches/demo/chat",
                                           headers={"Authorization":"Bearer "+token},
                                           json={"text":f"Hello from {source}"}) as r:
                        r.raise_for_status()
                        sent=await r.json()
                    received=await asyncio.gather(event(a,"chat"),event(b,"chat"))
                    assert received==[sent,sent]
                    await wait_for_redis(target,previous["received"]+1)
                print("Both workers published and received Redis notifications and shared chat")
                # Reopen the surviving worker from a common cursor after signup.
                await b.close()
                b = await connect(ports[1],x["seq"])
            await a.close()
            workers[0].terminate()
            await workers[0].wait()
            third = await ball(b)
            await b.close()
            workers[0] = await start(ports[0])
            if redis_url:
                await wait_for_redis(ports[0])
            a = await connect(ports[0],x["seq"])
            assert (await ball(a))["seq"]==third["seq"]
            await a.close()
            print("Two workers shared deliveries and replayed after restart")
    finally:
        for worker in workers:
            if worker.returncode is None:
                worker.terminate()
                await worker.wait()
        if uri:
            from pymongo import MongoClient
            with MongoClient(uri) as client:
                client.drop_database(database)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--redis",action="store_true",help="Require a working Redis Pub/Sub connection")
    args=parser.parse_args()
    url=os.getenv("REDIS_URL","")
    if args.redis and not url:
        url=dotenv_values(Path(__file__).resolve().parents[1]/".env").get("REDIS_URL")
        if not url:
            raise SystemExit("Set REDIS_URL before testing Redis.")
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(folder,url))
