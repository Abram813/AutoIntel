"""Configure explicitly authorized page/image origins without changing credentials."""
import os
import re
import shlex
import sys
import tempfile
from autointel.config import ROOT


def parse_hosts(value):
    items=[x.strip().lower() for x in value.split(',') if x.strip()]
    for item in items:
        if not re.fullmatch(r'[a-z0-9][a-z0-9.-]*\.[a-z]{2,63}',item) or '..' in item:
            raise ValueError('Use exact hostnames only, separated by commas (no https://, paths, ports or wildcards).')
    return ','.join(dict.fromkeys(items))


def main():
    if not sys.stdin.isatty(): raise SystemExit('Run this script in your own interactive Terminal.')
    target=ROOT/'.env'
    if not target.is_file(): raise SystemExit('Run ./configure-private.command first.')
    print('Authorize direct listing import for sources you have permission to retrieve.')
    print('Do not add restricted marketplace sites without explicit authorization. All direct requests also respect robots.txt.')
    print('Leave a hostname prompt blank to clear that allowlist.')
    if input('Do you have permission from the site operator for the sources you will add? (type YES): ').strip()!='YES': raise SystemExit('No changes made.')
    try:
        pages=parse_hosts(input('Authorized listing page hostnames (comma-separated): '))
        images=parse_hosts(input('Authorized image CDN hostnames (comma-separated; same page hosts already included): '))
    except ValueError as e: raise SystemExit(str(e)) from None
    photo_ai=input('Do you have applicable written authorization to send Auto.dev photos to an external AI service? (type YES to enable; otherwise preview only): ').strip()=='YES'
    updates={'AUTOINTEL_IMPORT_HOSTS':pages,'AUTOINTEL_IMPORT_IMAGE_HOSTS':images,'AUTOINTEL_PROVIDER_PHOTO_AI':'1' if photo_ai else '0'}
    original=target.read_text().splitlines()
    for k,v in updates.items():
        pattern=re.compile(r'^\s*(?:export\s+)?'+re.escape(k)+r'\s*=')
        original=[line for line in original if not pattern.match(line)]
        original.append(f'{k}={shlex.quote(v)}')
    fd,tmp=tempfile.mkstemp(prefix='.env-',dir=target.parent)
    try:
        with os.fdopen(fd,'w') as f: f.write('\n'.join(original)+'\n')
        os.chmod(tmp,0o600); os.replace(tmp,target)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    print('Saved authorized origins in the private .env. Restart ./start.command to activate.')

if __name__=='__main__': main()
