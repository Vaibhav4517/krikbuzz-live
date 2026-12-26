"""Local operations. Run python -m backend.manage from the project root."""
import argparse
import asyncio
import base64
import getpass
import os
import sys
import time
from dotenv import load_dotenv, set_key
from . import ENV_FILE

load_dotenv(ENV_FILE)
parser=argparse.ArgumentParser()
group=parser.add_mutually_exclusive_group(required=True)
group.add_argument("--admin",metavar="EMAIL")
group.add_argument("--fan",metavar="EMAIL")
group.add_argument("--push-keys",action="store_true")
group.add_argument("--setup-push",metavar="CONTACT",help="Save a new Web Push key pair and contact in .env")
group.add_argument("--check-ai",action="store_true",help="Check configured chat completions with a sample question")
group.add_argument("--check-db",action="store_true",help="Verify the configured database without changing match data")
group.add_argument("--clear-chat-before",type=int,metavar="UNIX_SECONDS",
                   help="Remove MongoDB fan messages older than the specified Unix time")
group.add_argument("--check-redis",action="store_true",help="Verify Redis Pub/Sub with a round trip")
group.add_argument("--setup-gemini",action="store_true",help="Test a Gemini key entered privately, then save it in .env")
args=parser.parse_args()
if args.check_ai or args.setup_gemini:
    if args.setup_gemini:
        if not sys.stdin.isatty():
            raise SystemExit("Run setup from an interactive terminal to keep the key hidden.")
        key=getpass.getpass("Paste the new Gemini API key (hidden) and press Enter: ").strip()
        if not key or not key.isascii() or not all(c.isalnum() or c in '._-' for c in key):
            raise SystemExit("Enter only the API key. No changes saved.")
        os.environ["GEMINI_API_KEY"]=key
    from . import intelligence as ai
    if not ai.KEY:
        raise SystemExit("No model key set. Use --setup-gemini or configure LLM_API_KEY.")
    result=asyncio.run(ai.complete(
        "Classify the requested statistic. Return exactly one label from top, rate, unknown",
        "Who is the top scorer?",timeout=12))
    if result.lower()!="top":
        raise SystemExit("Model check failed. Check the key, model, URL, quota and response format.")
    print("Model responded with the expected label.",ai.MODEL)
    if args.setup_gemini:
        set_key(str(ENV_FILE),"GEMINI_API_KEY",key)
        print("Saved the verified key to .env. Restart the server to load it.")
elif args.check_redis:
    from .redis_hub import check, RedisError
    if not os.getenv("REDIS_URL"):
        raise SystemExit("REDIS_URL is empty. Workers are using database polling.")
    try:
        asyncio.run(asyncio.wait_for(check(os.environ["REDIS_URL"]),5))
    except (RedisError, OSError, ValueError) as exc:
        raise SystemExit(f"Redis check failed ({type(exc).__name__}). Check REDIS_URL and Pub/Sub permissions.") from None
    print("Redis Pub/Sub round trip passed.")
elif args.push_keys or args.setup_push:
    from cryptography.hazmat.primitives import serialization as fmt
    from cryptography.hazmat.primitives.asymmetric import ec
    private=ec.generate_private_key(ec.SECP256R1())
    public=private.public_key().public_bytes(fmt.Encoding.X962,fmt.PublicFormat.UncompressedPoint)
    if args.setup_push:
        if os.getenv("VAPID_PRIVATE_KEY") or os.getenv("VAPID_PUBLIC_KEY"):
            raise SystemExit("Existing Web Push keys found. Keeping the current pair.")
        if not args.setup_push.startswith(("mailto:","https://")):
            raise SystemExit("Use a mailto: address or HTTPS contact page.")
        secret=private.private_numbers().private_value.to_bytes(32,"big")
        for name,value in [("VAPID_PRIVATE_KEY",secret),("VAPID_PUBLIC_KEY",public)]:
            set_key(str(ENV_FILE),name,base64.urlsafe_b64encode(value).decode().rstrip("="))
        set_key(str(ENV_FILE),"VAPID_CONTACT",args.setup_push)
        print("Saved Web Push configuration to .env. Restart all workers.")
        sys.exit(0)
    with os.fdopen(os.open("vapid.pem",os.O_CREAT|os.O_WRONLY|os.O_EXCL,0o600),"wb") as f:
        f.write(private.private_bytes(fmt.Encoding.PEM,fmt.PrivateFormat.TraditionalOpenSSL,fmt.NoEncryption()))
    print("VAPID_PRIVATE_KEY=vapid.pem")
    print("VAPID_PUBLIC_KEY="+base64.urlsafe_b64encode(public).decode().rstrip("="))
else:
    from .database import DB_ERRORS, database_hint, mongo, store
    try:
        if mongo:
            store.connect()
        if args.clear_chat_before is not None:
            if not mongo or not 0 < args.clear_chat_before <= time.time():
                raise SystemExit("Provide a past Unix timestamp in seconds and configure MongoDB.")
            count=store.clear_chat_before(args.clear_chat_before)
            print(f"Removed {count} old fan messages from {store.db.name}.")
        elif args.check_db:
            if mongo:
                store.db.state.find_one({"_id":"demo"},{"seq":1})
                print("MongoDB connected and readable.",store.db.name)
            else:
                store.latest()
                print("SQLite connected. Set MONGODB_URI to enable Atlas.")
        else:
            role="admin" if args.admin else "fan"
            email=(args.admin or args.fan).strip().lower()
            if not store.set_role(email,role):
                raise SystemExit("No account with that email. Register it first.")
            print("Role updated to",role)
    except DB_ERRORS as exc:
        raise SystemExit(f"Database connection failed ({type(exc).__name__}). {database_hint(exc)}") from None
    finally:
        if mongo and hasattr(store,"client"):
            store.client.close()
