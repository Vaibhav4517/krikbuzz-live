"""Run with python -m unittest -v. Tests own a temporary database."""
import asyncio
import os
import tempfile
import time
import unittest
from unittest.mock import patch
from aiohttp.test_utils import AioHTTPTestCase

temp = tempfile.TemporaryDirectory()
os.environ["DATABASE"] = temp.name+"/test.sqlite"
for var in ("REDIS_URL","LLM_API_KEY","VAPID_PRIVATE_KEY"):
    os.environ.pop(var,None)
import server
import cricket
import intelligence as ai


class Rules(unittest.TestCase):
    def test_extras_strike_and_over(self):
        s = cricket.start()
        for i,x in enumerate(["Wd","Nb",1,2,3,4,6,0]):
            b = cricket.deliver(s,i+1,x)
            self.assertEqual(b["next"]["over"],2)
        self.assertEqual((s["runs"],s["extras"],s["overs"],s["runRate"]),(18,2,"1.0",18))
        self.assertEqual(s["strike"],1)
        self.assertTrue(b["closed"])
        self.assertEqual(b["overRuns"],18)

    def test_bucket_boundaries(self):
        for runs,expected in [(0,[10,3,0]),(5,[10,3,0]),(6,[3,10,3]),(10,[3,10,3]),(11,[0,3,10])]:
            self.assertEqual([cricket.points(bucket,runs) for bucket in cricket.BUCKETS],expected)

    def test_reset_and_chase(self):
        s=cricket.start()
        for i in range(120):
            cricket.deliver(s,i,0)
        self.assertTrue(s["ended"])
        s=cricket.deliver(s,121,1)["score"]
        self.assertTrue(s["ended"])
        self.assertEqual(s["innings"],2)
        s=cricket.deliver(s,122,0)["score"]
        self.assertEqual(s["game"],2)
        for i in range(10):
            cricket.deliver(s,123+i,"W")
        self.assertTrue(s["ended"])


class Contract(AioHTTPTestCase):
    async def get_application(self):
        return server.app

    async def test_live_contract(self):
        get,post=self.client.get,self.client.post
        base="/api/matches/demo/"
        self.assertEqual(await (await get("/api/health")).json(),{"status":"ok"})
        self.assertEqual((await (await get("/api/matches")).json())["matches"][0]["id"],"demo")
        account=dict(email="fan@example.org",password="password01",name="Fan",role="admin")
        auth=await (await post("/api/auth/signup",json=account)).json()
        self.assertEqual(auth["user"]["role"],"fan")
        self.assertEqual((await post("/api/auth/signup",json=account)).status,409)
        login=await (await post("/api/auth/login",json=account)).json()
        headers={"Authorization":"Bearer "+login["token"]}
        async def send(path,**data):
            return await post(base+path,json=data,headers=headers)
        self.assertEqual((await send("simulate")).status,403)
        self.assertEqual((await post(base+"simulate",json={})).status,401)
        self.assertEqual((await send("chat",text="you idiot")).status,422)
        server.db.execute("DELETE FROM attempts")
        for _ in range(5):
            self.assertEqual((await send("chat",text="Great shot")).status,200)
        self.assertEqual((await send("chat",text="again")).status,429)
        self.assertEqual((await (await send("ask",question="weather tomorrow?")).json())["answer"],ai.REFUSAL)
        self.assertIn("runs",(await (await send("ask",question="who is top scorer?")).json())["answer"] if server.latest()["score"]["runs"] else "runs")
        server.db.execute("UPDATE users SET role='admin'")
        self.assertEqual((await send("simulate")).status,200)
        target=server.latest()["next"]
        requests=await asyncio.gather(*(send("predictions",**target,bucket="0-5") for _ in range(2)))
        self.assertEqual(sorted(r.status for r in requests),[200,409])
        with patch("cricket.random.choice",return_value=0):
            while server.latest()["over"]<target["over"]:
                server.advance(True)
            self.assertEqual((await send("predictions",**target,bucket="6-10")).status,409)
            while not server.latest()["closed"]:
                server.advance(True)
        self.assertEqual((await (await get(base+"leaderboard")).json())["leaderboard"][0]["points"],10)
        seq=server.latest()["seq"]
        balls=(await (await get(base+"balls?since="+str(seq-3))).json())["balls"]
        self.assertEqual([b["seq"] for b in balls],list(range(seq-2,seq+1)))
        ws=await self.client.ws_connect("/ws?matchId=demo&since="+str(seq-3))
        server.advance(True)
        self.assertEqual([(await ws.receive_json(timeout=2))["seq"] for _ in range(4)],list(range(seq-2,seq+2)))
        await ws.close()
        await self.fanout()

    async def fanout(self):
        seq=server.latest()["seq"]
        clients=await asyncio.gather(*(self.client.ws_connect("/ws?matchId=demo&since="+str(seq)) for _ in range(50)))
        async def observe(ws):
            delays=[]
            for i in range(1,4):
                while True:
                    event=await ws.receive_json(timeout=3.5)
                    if event["type"]=="ball":
                        break
                self.assertEqual(event["seq"],seq+i)
                delays.append(time.time()-event["created"])
            return max(delays)
        worst=max(await asyncio.gather(*(observe(ws) for ws in clients)))
        print(f"50 local sockets, 150 deliveries, worst {1000*worst:.1f} ms")
        await asyncio.gather(*(ws.close() for ws in clients))
        self.assertLess(worst,1)


class Guardrails(unittest.IsolatedAsyncioTestCase):
    async def test_model_cannot_supply_a_number(self):
        b=cricket.deliver(cricket.start(),1,4)
        with patch("intelligence.complete",return_value="BATTER scores 999 off BOWLER PLAY!"):
            self.assertNotIn("999",await ai.commentary(b))
            self.assertIn("4 runs",await ai.answer("Who is the top scorer?",b["score"]))
        with patch("intelligence.complete",return_value="BOWLER bowls to BATTER — PLAY!"):
            self.assertIn("bowls to",await ai.commentary(b))
        self.assertEqual(len(await ai.summary(b["score"])),3)
        self.assertEqual(await ai.answer("What is the weather?",b["score"]),ai.REFUSAL)

    async def test_moderation(self):
        with patch("intelligence.complete",return_value="block"):
            self.assertTrue(await ai.blocked("a rude message"))
        with patch("intelligence.KEY","enabled"), patch("intelligence.complete",return_value=""):
            self.assertTrue(await ai.blocked("provider timeout"))
