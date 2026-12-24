"""Exercise two workers and 50 WebSockets with a disposable Docker Redis.

Run from the project root with python -m tests.redis_failover.
No application database, model key, or existing broker is used.
"""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time

from aiohttp import ClientSession, ClientError


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def docker(*args):
    return (await asyncio.to_thread(subprocess.check_output, ["docker", *args], text=True)).strip()


async def run(directory):
    redis_port = free_port()
    workers, sockets, latencies = [], [], []
    container = None

    async def start_redis():
        return await docker("run", "--rm", "-d", "-p", f"127.0.0.1:{redis_port}:6379",
                            "redis:7-alpine", "redis-server", "--save", "", "--appendonly", "no")

    async with ClientSession() as client:
        async def wait_mode(origin, expected):
            for _ in range(120):
                try:
                    async with client.get(origin+"/api/matches/demo/realtime") as response:
                        if (await response.json())["transport"] == expected:
                            return
                except ClientError:
                    pass
                await asyncio.sleep(.1)
            raise AssertionError(f"{origin} did not enter {expected} mode")

        async def observe(ws, cursor):
            while True:
                message = await ws.receive_json(timeout=4)
                if message["type"] != "ball":
                    continue
                cursor += 1
                assert message["seq"] == cursor, (message["seq"], cursor)
                latencies.append(time.time()-message["created"])
                counts[ws] = cursor

        async def verify_delivery(mode):
            await asyncio.gather(*(wait_mode(origin,mode) for origin in origins))
            target = max(counts.values())+1
            async with asyncio.timeout(5):
                while min(counts.values()) < target:
                    for reader in readers:
                        if reader.done():
                            reader.result()
                    await asyncio.sleep(.05)
            print(f"{mode}: all 50 clients reached ball {target} in sequence")

        readers = []
        try:
            container = await start_redis()
            origins = []
            for _ in range(2):
                port = free_port()
                env = dict(os.environ, HOST="127.0.0.1", PORT=str(port),
                           DATABASE=directory+"/test.sqlite", MONGODB_URI="",
                           GEMINI_API_KEY="", LLM_API_KEY="", VAPID_PRIVATE_KEY="",
                           REDIS_URL=f"redis://127.0.0.1:{redis_port}/0")
                proc = await asyncio.create_subprocess_exec(sys.executable,"-m","backend.server",env=env)
                workers.append(proc)
                origins.append(f"http://127.0.0.1:{port}")
                await wait_mode(origins[-1],"redis")
            async with client.get(origins[0]+"/api/matches") as response:
                start = (await response.json())["matches"][0]["seq"]
            sockets = await asyncio.gather(*(client.ws_connect(
                origins[i%2]+f"/ws?matchId=demo&since={start}") for i in range(50)))
            counts = dict.fromkeys(sockets,start)
            readers = [asyncio.create_task(observe(ws,start)) for ws in sockets]
            await verify_delivery("redis")
            await docker("stop",container)
            container = None
            await verify_delivery("polling")
            container = await start_redis()
            await verify_delivery("redis")
            print(f"Worst latency {max(latencies)*1000:.1f} ms across {len(latencies)} deliveries")
            assert max(latencies) < 1
        finally:
            for reader in readers:
                reader.cancel()
            await asyncio.gather(*readers,return_exceptions=True)
            await asyncio.gather(*(ws.close() for ws in sockets),return_exceptions=True)
            for proc in workers:
                if proc.returncode is None:
                    proc.terminate()
                await proc.wait()
            if container:
                await docker("stop",container)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(run(folder))
