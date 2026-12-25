"""A local provider and a controllable clock exercise failures without using API quota."""
import asyncio
import json
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

from backend import cricket, intelligence as ai
from backend.model_client import ModelClient, retry_delay


class ModelRecovery(AioHTTPTestCase):
    async def get_application(self):
        self.requests = []
        self.now = 1000
        self.model = ModelClient(clock=lambda: self.now)
        self.code = 200
        self.output = "top"
        self.headers = {}
        self.error = {}
        self.delay = 0

        async def provider(request):
            self.requests.append(await request.json())
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.code != 200:
                return web.json_response(self.error,status=self.code,headers=self.headers)
            return web.json_response({"choices":[{"message":{"content":self.output}}]})

        app = web.Application()
        app.router.add_post("/model",provider)
        return app

    async def asyncSetUp(self):
        await super().asyncSetUp()
        await self.model.start()
        self.addAsyncCleanup(self.model.close)
        config = patch.multiple(ai,KEY="test-only",URL=str(self.server.make_url("/model")),client=self.model,PER_BALL=False)
        config.start()
        self.addCleanup(config.stop)

    async def test_quota_recovery_one_probe_and_no_stale_score(self):
        self.code = 429
        self.headers = {"Retry-After":"75"}
        self.error = {"error":{"details":[{"retryDelay":"90.5s"}]}}
        score = cricket.deliver(cricket.start(),1,4)["score"]
        with self.assertLogs("backend.model_client",level="WARNING") as logs:
            answer,source = await ai.answer_with_source("Who is the top scorer?",score)
            self.assertIn("4 runs",answer)
            self.assertEqual(source,"scorecard")
            self.assertEqual(self.model.status()["retryAfter"],91)
            self.now += 90
            for _ in range(20):
                await ai.commentary(cricket.deliver(cricket.start(),1,6))
            self.assertEqual(len(logs.output),1)
        self.assertEqual(len(self.requests),1)
        self.now += 1
        self.code = 200
        self.delay = .03
        answers = await asyncio.gather(*(ai.answer("Who is the top scorer?",score) for _ in range(20)))
        self.assertEqual(len(set(answers)),1)
        self.assertEqual(len(self.requests),2)
        self.assertEqual(self.model.status()["state"],"ready")
        cricket.deliver(score,2,6)
        self.assertIn("10 runs",await ai.answer("Who is the top scorer?",score))
        self.assertEqual(len(self.requests),2)

    async def test_timeout_and_503_back_off_then_recover(self):
        self.delay = .1
        with self.assertLogs("backend.model_client",level="WARNING"):
            self.assertEqual(await ai.complete("test","text",timeout=.02),"")
            self.assertEqual(self.model.status()["reason"],"TimeoutError")
            self.assertEqual(self.model.status()["retryAfter"],10)
            self.assertEqual(await ai.complete("test","text"),"")
            self.now += 10
            self.delay = 0
            self.code = 503
            self.assertEqual(await ai.complete("test","text"),"")
            self.assertEqual(self.model.status()["retryAfter"],20)
            self.now += 20
            self.code = 200
            self.assertEqual(await ai.complete("test","text"),"top")
        # A timeout can happen during connection setup, before the provider
        # receives the request. Count attempts at the client in either case.
        self.assertEqual(self.model.calls,3)
        self.assertEqual(self.model.failures,0)
        self.assertEqual(retry_delay("120",{}),120)
        self.assertEqual(retry_delay("invalid",{}),0)

    async def test_template_reuse_does_not_reuse_players_or_totals(self):
        self.output = ai.TEMPLATES[4]
        a = cricket.deliver(cricket.start(),1,4)
        b = dict(a,batter="Another batter",bowler="Another bowler",overRuns=8)
        self.assertIn("4 from the over",await ai.commentary(a))
        line = await ai.commentary(b)
        self.assertIn("Another bowler to Another batter",line)
        self.assertIn("8 from the over",line)
        self.assertEqual(len(self.requests),1)
        self.assertEqual(self.model.hits,1)
        self.assertNotIn(a["batter"],json.dumps(self.requests))

    async def test_individual_commentary_uses_only_one_delivery(self):
        self.output=ai.TEMPLATES[0]
        with patch.object(ai,"PER_BALL",True):
            for seq in (15,16):
                ball=cricket.deliver(cricket.start(),seq,4)
                self.assertIn(ball["batter"],await ai.commentary(ball))
        self.assertEqual(len(self.requests),2)
        self.assertFalse(self.model.cache)
        for seq,request in enumerate(self.requests,15):
            facts=json.loads(request["messages"][1]["content"])
            self.assertEqual((facts["seq"],facts["outcome"]),(seq,4))
            self.assertNotIn("score",facts)

    async def test_budget_preserves_chat_and_question_capacity(self):
        self.output = ai.TEMPLATES[0]
        for i in range(30):
            await ai.commentary(cricket.deliver(cricket.start(),i,[1,2,4,6,0][i%5]))
        self.assertEqual(len(self.requests),3)
        self.output = "ALLOW"
        self.assertFalse(await ai.blocked("That's quite a start"))
        self.assertFalse(await ai.blocked("That's quite a start"))
        self.assertEqual(len(self.requests),4)
        self.output = "top"
        await ai.answer("Top scorer?",cricket.start())
        self.assertEqual(len(self.requests),5)
        self.assertEqual(await ai.complete("test","limit"),"")
        self.assertEqual(self.model.status()["reason"],"minute limit")
        self.assertEqual(self.model.status()["retryAfter"],60)
        self.now += 60
        self.assertEqual(self.model.status()["state"],"ready")
        self.assertEqual(await ai.complete("test","again"),"top")
        self.assertEqual(len(self.requests),6)
