"""Interactive local secret configuration. Never send keys through chat or Git."""
from pathlib import Path
import getpass
import os
import re
import secrets
import shlex
import sys
import tempfile
from autointel.config import ROOT

def main():
    if not sys.stdin.isatty():raise SystemExit("Run this script in your own interactive Terminal.")
    target=ROOT/".env"
    original=target.read_text() if target.exists() else ""
    print("AutoIntel private developer setup")
    print("Auto.dev developer key: https://www.auto.dev/dashboard/api-keys")
    print("Use only an account and license you are authorized to use. Free data is for private evaluation.")
    if input("Confirm private evaluation and provider permission (type YES): ").strip()!="YES":
        raise SystemExit("No changes made.")
    auto=getpass.getpass("Auto.dev API key (leave blank to keep existing/off): ").strip()
    print("Gemini key: https://aistudio.google.com/apikey — use a Free-tier project. Do not enable billing.")
    print("Photos submitted to Gemini free services may be used to improve products. Remove personal or sensitive content.")
    vision=getpass.getpass("Gemini API key (leave blank to keep existing/off): ").strip()
    if not auto and not vision:raise SystemExit("No new credentials provided. No changes made.")
    update={}
    if auto:update.update(AUTODEV_API_KEY=auto,AUTOINTEL_LIVE_ENABLED="1")
    if vision:
        if input("Confirm this Gemini project has free-tier access and billing is off (type YES): ").strip()=="YES":
            update.update(GEMINI_API_KEY=vision,AUTOINTEL_VISION_ENABLED="1",AUTOINTEL_VISION_PROVIDER="gemini",AUTOINTEL_VISION_MODEL="gemini-3.8-flash")
        else:print("Vision configuration unchanged.")
    if not update:raise SystemExit("No changes made.")
    if not re.search(r"^\s*(?:export\s+)?AUTOINTEL_PRIVATE_TOKEN\s*=\s*\S+",original,re.M):
        update["AUTOINTEL_PRIVATE_TOKEN"]=secrets.token_urlsafe(32)
    lines=original.splitlines()
    for k,v in update.items():
        line=f"{k}={shlex.quote(v)}"
        pattern=re.compile(r"^\s*(?:export\s+)?"+re.escape(k)+r"\s*=")
        lines=[old for old in lines if not pattern.match(old)]
        lines.append(line)
    fd,tmp=tempfile.mkstemp(prefix=".env-",dir=target.parent)
    try:
        with os.fdopen(fd,"w") as f:f.write("\n".join(lines)+"\n")
        os.chmod(tmp,0o600)
        os.replace(tmp,target)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    print("Configuration saved in .env (file permissions 0600). It is ignored by Git.")
    print("To copy only the private app token on macOS, run:")
    print('  source .env; printf "%s" "$AUTOINTEL_PRIVATE_TOKEN" | pbcopy')
    print("Then run ./start.command and paste that private token into Buying assistant (not the provider keys).")
    print("Do not share API keys or the private token.")

if __name__=="__main__":main()
