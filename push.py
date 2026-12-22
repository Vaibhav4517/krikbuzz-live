import asyncio
import json
import os
from urllib.parse import urlsplit
from storage import db

PUBLIC = os.getenv("VAPID_PUBLIC_KEY","")
PRIVATE = os.getenv("VAPID_PRIVATE_KEY")
CONTACT = os.getenv("VAPID_CONTACT")


def valid(sub):
    url = urlsplit(sub["endpoint"])
    host = url.hostname or ""
    return (url.scheme=="https" and url.netloc==host and
            (host in ("fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com")
             or host.endswith(".push.apple.com") or host.endswith(".notify.windows.com"))
            and all(isinstance(sub["keys"][key],str) for key in ("p256dh","auth")))


async def notify(ball):
    if not (PRIVATE and CONTACT and ball["wicket"]):
        return
    from pywebpush import webpush, WebPushException
    for row in db.execute("SELECT * FROM subscriptions").fetchall():
        try:
            await asyncio.to_thread(webpush,subscription_info=json.loads(row["data"]),
                data=ball["commentary"],vapid_private_key=PRIVATE,vapid_claims={"sub":CONTACT},timeout=5)
        except WebPushException as e:
            if getattr(e.response,"status_code",None) in (404,410):
                db.execute("DELETE FROM subscriptions WHERE endpoint=?",(row["endpoint"],))
        except Exception as e:
            print("Push failed",type(e).__name__)
