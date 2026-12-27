"""Redis wakes peer workers. The database remains the ordered event log."""
import asyncio
import os
import uuid

from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError


def channel():
    return os.getenv("REDIS_CHANNEL") or "krikbuzz:demo"


def client(url):
    # The listener handles reconnects so it can report polling mode immediately.
    return Redis.from_url(url, decode_responses=True, socket_connect_timeout=2,
                          socket_keepalive=True, health_check_interval=15,
                          retry=Retry(NoBackoff(), 0))


class RedisHub:
    def __init__(self, url, wake):
        self.redis = client(url) if url else None
        self.channel = channel()
        self.worker = uuid.uuid4().hex
        self.wake = wake
        self.pending = asyncio.Event()
        self.subscribed = False
        self.published = 0
        self.received = 0

    def status(self):
        return dict(transport="redis" if self.subscribed else "polling",
                    configured=self.redis is not None, published=self.published,
                    received=self.received)

    def signal(self,*,local=True):
        # Several commits can share one notification. The reader drains all
        # events after its cursor, including any events committed by peers.
        if local:
            self.wake.set()
        if self.redis is not None:
            self.pending.set()

    async def publish(self):
        while True:
            await self.pending.wait()
            self.pending.clear()
            try:
                await asyncio.wait_for(self.redis.publish(self.channel, self.worker), 2)
                self.published += 1
            except (RedisError, OSError):
                # A broker outage must never stall a delivery or grow a task queue.
                await asyncio.sleep(1)

    async def listen(self):
        delay = .25
        while True:
            try:
                async with self.redis.pubsub() as sub:
                    await sub.subscribe(self.channel)
                    async for msg in sub.listen():
                        if msg["type"] == "subscribe":
                            self.subscribed = True
                            delay = .25
                            self.wake.set()  # Catch up after a reconnect.
                        elif msg["type"] == "message" and msg["data"] != self.worker:
                            self.received += 1
                            self.wake.set()
            except (RedisError, OSError):
                pass
            finally:
                self.subscribed = False
                self.wake.set()
            await asyncio.sleep(delay)
            delay = min(5, delay * 2)

    async def close(self):
        if self.redis is not None:
            await self.redis.aclose()


async def check(url):
    """Verify publish and subscribe access without changing any stored data."""
    async with client(url) as redis:
        async with redis.pubsub() as sub:
            name = channel()
            await sub.subscribe(name)
            await sub.get_message(timeout=None)  # Subscription acknowledgement.
            token = uuid.uuid4().hex
            await redis.publish(name, token)
            async for msg in sub.listen():
                if msg["type"] == "message" and msg["data"] == token:
                    return
