"""Local operations. Run from the same directory as server.py."""
import argparse
import asyncio
import base64
import os
from dotenv import load_dotenv

load_dotenv()
parser=argparse.ArgumentParser()
group=parser.add_mutually_exclusive_group(required=True)
group.add_argument("--admin",metavar="EMAIL")
group.add_argument("--fan",metavar="EMAIL")
group.add_argument("--push-keys",action="store_true")
group.add_argument("--check-ai",action="store_true",help="Check configured chat completions with a sample question")
args=parser.parse_args()
if args.check_ai:
    import intelligence as ai
    if not ai.KEY:
        raise SystemExit("LLM_API_KEY is missing. Model features are in local fallback mode.")
    result=asyncio.run(ai.complete(
        "Classify the requested statistic. Return exactly one label from top, rate, unknown",
        "Who is the top scorer?"))
    if result!="top":
        raise SystemExit("Model check failed. Check the key, model, URL, quota and response format.")
    print("Model responded with the expected label.",ai.MODEL)
elif args.push_keys:
    from cryptography.hazmat.primitives import serialization as fmt
    from cryptography.hazmat.primitives.asymmetric import ec
    private=ec.generate_private_key(ec.SECP256R1())
    public=private.public_key().public_bytes(fmt.Encoding.X962,fmt.PublicFormat.UncompressedPoint)
    with os.fdopen(os.open("vapid.pem",os.O_CREAT|os.O_WRONLY|os.O_EXCL,0o600),"wb") as f:
        f.write(private.private_bytes(fmt.Encoding.PEM,fmt.PrivateFormat.TraditionalOpenSSL,fmt.NoEncryption()))
    print("VAPID_PRIVATE_KEY=vapid.pem")
    print("VAPID_PUBLIC_KEY="+base64.urlsafe_b64encode(public).decode().rstrip("="))
else:
    from storage import db
    role="admin" if args.admin else "fan"
    email=(args.admin or args.fan).strip().lower()
    if not db.execute("UPDATE users SET role=? WHERE email=?",(role,email)).rowcount:
        raise SystemExit("No account with that email. Register it first.")
    print("Role updated to",role)
