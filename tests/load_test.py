"""Read-only live-link check. Only run against a service you operate."""
import asyncio
import sys
import time
from aiohttp import ClientSession,ClientTimeout


async def main(base):
    async with ClientSession(timeout=ClientTimeout(total=15)) as client:
        async with client.get(base+"/api/matches") as response:
            response.raise_for_status()
            cursor=(await response.json())["matches"][0]["seq"]
        url=base.replace("https://","wss://").replace("http://","ws://")
        sockets=await asyncio.gather(*(client.ws_connect(f"{url}/ws?matchId=demo&since={cursor}") for _ in range(50)))
        cutoff=time.time()
        async def consume(ws):
            expected=cursor+1
            observations={}
            while len(observations)<5:
                event=await ws.receive_json(timeout=5)
                if event["type"]!="ball":
                    continue
                assert event["seq"]==expected, (expected,event["seq"])
                expected+=1
                if event["created"]>=cutoff:
                    observations[event["seq"]]=time.time()-event["created"]
            return observations
        try:
            results=await asyncio.gather(*(consume(ws) for ws in sockets))
            assert all(r.keys()==results[0].keys() for r in results)
            for seq in results[0]:
                times=[r[seq] for r in results]
                print(f"Ball {seq} across 50 clients. Worst {max(times)*1000:.1f} ms, spread {(max(times)-min(times))*1000:.1f} ms")
            assert all(0<=d<1 for r in results for d in r.values()),"Latency or clock sync outside target"
        finally:
            await asyncio.gather(*(ws.close() for ws in sockets))


if __name__=="__main__":
    asyncio.run(main(sys.argv[1].rstrip("/") if len(sys.argv)>1 else "http://127.0.0.1:8000"))
