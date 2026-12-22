"""Verify two API workers, a shared clock and restart recovery on a temporary DB."""
import asyncio
import os
import sys
import tempfile
from aiohttp import ClientSession


async def run(directory):
    ports = [9124,9125]
    async def start(port):
        env = dict(os.environ,PORT=str(port),DATABASE=directory+"/match.sqlite",LLM_API_KEY="",VAPID_PRIVATE_KEY="",REDIS_URL=os.getenv("REDIS_URL",""))
        proc = await asyncio.create_subprocess_exec(sys.executable,"server.py",env=env)
        await asyncio.sleep(.7)
        return proc

    workers = []
    try:
        for port in ports:
            workers.append(await start(port))
        async with ClientSession() as client:
            async def connect(port,seq):
                return await client.ws_connect(f"http://127.0.0.1:{port}/ws?matchId=demo&since={seq}")

            async def ball(ws):
                while True:
                    b = await ws.receive_json(timeout=3.5)
                    if b["type"]=="ball":
                        return b

            a,b = [await connect(p,0) for p in ports]
            first,second = await asyncio.gather(ball(a),ball(b))
            assert first==second
            x,y = await asyncio.gather(ball(a),ball(b))
            assert x==y and x["seq"]==first["seq"]+1 and 2.4<=x["created"]-first["created"]<=3
            await a.close()
            workers[0].terminate()
            await workers[0].wait()
            third = await ball(b)
            await b.close()
            workers[0] = await start(ports[0])
            a = await connect(ports[0],x["seq"])
            assert (await ball(a))["seq"]==third["seq"]
            await a.close()
            print("Two workers shared deliveries and replayed after restart")
    finally:
        for worker in workers:
            if worker.returncode is None:
                worker.terminate()
                await worker.wait()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(folder))
