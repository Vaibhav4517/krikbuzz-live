"""Run the bonus UI checks with a temporary match and simulated push transport."""
import asyncio
import base64
import os
from unittest.mock import patch

from aiohttp.test_utils import TestServer
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


async def run():
    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
    def encode(value):
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    os.environ.update(DATABASE=":memory:",MONGODB_URI="",GEMINI_API_KEY="",LLM_API_KEY="",REDIS_URL="",
                      VAPID_PRIVATE_KEY=encode(private.private_numbers().private_value.to_bytes(32,"big")),
                      VAPID_PUBLIC_KEY=encode(public),VAPID_CONTACT="https://example.org/contact")
    from backend import server
    assert server.push.SIGNER
    with patch("backend.push.webpush"):
        async with TestServer(server.app) as local:
            proc = await asyncio.create_subprocess_exec("node","tests/bonus.cjs",
                env=dict(os.environ,TEST_HOST=str(local.make_url("/"))))
            if await proc.wait():
                raise SystemExit("Bonus browser checks failed")
            assert not server.store.subscriptions()


if __name__=="__main__":
    asyncio.run(run())
