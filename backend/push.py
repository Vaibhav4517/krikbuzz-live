import asyncio
import base64
import json
import logging
import os
import re
from urllib.parse import urlsplit
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import webpush, WebPushException
from .database import call, store

PUBLIC = os.getenv("VAPID_PUBLIC_KEY","")
PRIVATE = os.getenv("VAPID_PRIVATE_KEY")
CONTACT = os.getenv("VAPID_CONTACT")
log = logging.getLogger(__name__)


def load_signer():
    if not PRIVATE or not CONTACT or not PUBLIC:
        return None
    try:
        signer = Vapid.from_file(PRIVATE) if os.path.isfile(PRIVATE) else Vapid.from_string(PRIVATE)
        public = signer.public_key.public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint)
        if base64.urlsafe_b64encode(public).decode().rstrip("=") != PUBLIC:
            raise ValueError("Mismatched keys")
        # py_vapid defaults to mailto only. Validate HTTPS contacts here.
        if re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[^\s?#]*)?",CONTACT):
            signer.conf = {"no-strict": True}
        signer.sign({"sub":CONTACT,"aud":"https://fcm.googleapis.com"})
        return signer
    except Exception as error:
        log.warning("Background alerts disabled. Check VAPID keys and contact (%s).",type(error).__name__)
        return None


SIGNER = load_signer()
slots = asyncio.Semaphore(8)


def valid(sub):
    if not isinstance(sub.get("endpoint"),str) or not isinstance(sub.get("keys"),dict):
        return False
    url = urlsplit(sub["endpoint"])
    host = url.hostname or ""
    if not (url.scheme=="https" and url.netloc==host and len(url.path)>1 and not url.fragment and
            (host in ("fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com")
             or host.endswith(".push.apple.com") or host.endswith(".notify.windows.com"))):
        return False
    try:
        keys = sub["keys"]
        if not all(isinstance(keys.get(k),str) and re.fullmatch(r"[A-Za-z0-9_-]+={0,2}",keys[k])
                   for k in ("p256dh","auth")):
            return False
        point = base64.urlsafe_b64decode(keys["p256dh"]+"==")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),point)
        return len(point)==65 and len(base64.urlsafe_b64decode(keys["auth"]+"=="))==16
    except ValueError:
        return False


async def send(sub, payload):
    async with slots:
        try:
            await asyncio.to_thread(webpush,subscription_info=sub,data=payload,ttl=60,
                vapid_private_key=SIGNER,vapid_claims={"sub":CONTACT},timeout=5)
        except WebPushException as error:
            status = getattr(error.response,"status_code",None)
            if status in (404,410):
                await call(store.unsubscribe,sub["endpoint"])
            else:
                log.warning("Wicket alert failed (HTTP %s)",status)
        except Exception as error:
            log.warning("Wicket alert failed (%s)",type(error).__name__)


async def notify(ball):
    if not SIGNER or not ball["wicket"]:
        return
    s = ball["score"]
    payload = json.dumps(dict(seq=ball["seq"],title=f"Wicket! · {s['team']} {s['runs']}/{s['wickets']}",
                              body=f"{ball['batter']} b {ball['bowler']} · {s['overs']} ov"))
    subs = await call(store.subscriptions)
    for i in range(0,len(subs),8):
        await asyncio.gather(*(send(sub,payload) for sub in subs[i:i+8]))
