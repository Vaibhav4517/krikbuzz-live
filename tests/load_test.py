"""Read-only live-link check. Only run against a service you operate."""
import asyncio
import sys
import time
from aiohttp import ClientSession,ClientTimeout


async def read_json(client,url):
    async with client.get(url) as response:
        response.raise_for_status()
        return await response.json()


async def next_ball(ws):
    async with asyncio.timeout(6):
        while True:
            event=await ws.receive_json()
            if event["type"]=="ball":
                return event


async def verify_replay(client,base,url,cursor):
    # Deliberately reconnect several deliveries behind, then follow the stream
    # through the boundary between durable history and new live deliveries.
    history=await read_json(client,f"{base}/api/matches/demo/balls?since={cursor}")
    balls=history["balls"]
    assert len(balls)>=3,"Missing HTTP delivery history"
    async with client.ws_connect(f"{url}/ws?matchId=demo&since={cursor}") as ws:
        for stored in balls:
            cursor+=1
            event=await next_ball(ws)
            assert stored["seq"]==event["seq"]==cursor,"Replay sequence gap"
            assert event["score"]==stored["score"],"Replay differs from stored score"
        assert (await next_ball(ws))["seq"]==cursor+1,"Gap when switching to live"
    print(f"HTTP and WebSocket replay matched for {len(balls)} balls and continued in order.")


async def main(base):
    async with ClientSession(timeout=ClientTimeout(total=15)) as client:
        assert await read_json(client,base+"/api/health")=={"status":"ok"}
        assert await read_json(client,base+"/api/ready")=={"status":"ready"}
        matches=await read_json(client,base+"/api/matches")
        cursor=next(m["seq"] for m in matches["matches"] if m["id"]=="demo")
        status=await read_json(client,base+"/api/matches/demo/realtime")
        print("Transport:",status["transport"],"AI state:",status["ai"]["state"])
        url=base.replace("https://","wss://").replace("http://","ws://")
        sockets=[]
        async def connect():
            sockets.append(await client.ws_connect(f"{url}/ws?matchId=demo&since={cursor}"))

        async def consume(ws):
            expected=cursor+1
            observations={}
            previous=None
            while len(observations)<5:
                event=await next_ball(ws)
                assert event["seq"]==expected, (expected,event["seq"])
                expected+=1
                if event["created"]>=cutoff:
                    observations[event["seq"]]=time.time()-event["created"]
                    if previous is not None:
                        assert event["created"]-previous<=3,"Simulator exceeded three seconds"
                    previous=event["created"]
                    assert event["commentary"].strip(),"Empty commentary"
            return observations
        try:
            async with asyncio.TaskGroup() as group:
                for _ in range(50):
                    group.create_task(connect())
            cutoff=time.time()
            results=await asyncio.gather(*(consume(ws) for ws in sockets))
            assert all(r.keys()==results[0].keys() for r in results)
            for seq in results[0]:
                times=[r[seq] for r in results]
                print(f"Ball {seq} across 50 clients. Worst {max(times)*1000:.1f} ms, spread {(max(times)-min(times))*1000:.1f} ms")
            assert all(0<=d<1 for r in results for d in r.values()),"Latency or clock sync outside target"
        finally:
            await asyncio.gather(*(ws.close() for ws in sockets))
        await verify_replay(client,base,url,max(results[0])-3)


if __name__=="__main__":
    asyncio.run(main(sys.argv[1].rstrip("/") if len(sys.argv)>1 else "http://127.0.0.1:8000"))
