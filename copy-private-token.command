#!/bin/zsh
# Explicit local action: copy the existing private-access token without printing it.
set -euo pipefail
cd "$(dirname "$0")"
python3 - <<'PY'
import pathlib,re,shlex,subprocess
path=pathlib.Path('.env')
if not path.is_file():
    raise SystemExit('No local .env found. Configure private access first.')
for line in path.read_text().splitlines():
    match=re.match(r'^\s*(?:export\s+)?AUTOINTEL_PRIVATE_TOKEN\s*=\s*(.*?)\s*$',line)
    if match:
        values=shlex.split(match[1],comments=True)
        if len(values)==1 and len(values[0])>=24:
            subprocess.run(['/usr/bin/pbcopy'],input=values[0],text=True,check=True)
            print('Private access token copied. Paste it into your hosted AutoIntel Buying assistant. Clear the clipboard after use; do not share the token.')
            break
else:
    raise SystemExit('No configured private access token found.')
PY
