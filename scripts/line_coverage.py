"""Local executable-line hit estimate using Python's standard-library trace metadata.

CI uses pytest-cov instead. This diagnostic avoids claiming coverage.py results
when that package is not installed and counts worker-thread execution.
"""
from pathlib import Path
import json
import sys
import threading
import trace
import pytest

ROOT=Path(__file__).resolve().parents[1]
PACKAGE=ROOT/"autointel"
hits=set()
prefix=str(PACKAGE.resolve())+"/"

def tracer(frame,event,arg):
    filename=frame.f_code.co_filename
    if event=="call":
        return tracer if filename.startswith(prefix) else None
    if event=="line" and filename.startswith(prefix):
        hits.add((filename,frame.f_lineno))
    return tracer

def main():
    threading.settrace(tracer);sys.settrace(tracer)
    try:status=pytest.main(["-q","tests"])
    finally:sys.settrace(None);threading.settrace(None)
    summary={}
    for file in sorted(PACKAGE.glob("*.py")):
        lines=set(trace._find_executable_linenos(str(file)))
        if not lines:continue
        covered={n for f,n in hits if f==str(file)}&lines
        summary[file.name]={"hit":len(covered),"executable":len(lines),"percent":round(100*len(covered)/len(lines),1)}
    executed=sum(d["hit"] for d in summary.values());total=sum(d["executable"] for d in summary.values())
    report={"method":"stdlib trace executable-line estimate; not pytest-cov branch coverage",
            "test_exit_code":int(status),"hit":executed,"executable":total,
            "percent":round(100*executed/total,1),"modules":summary}
    (ROOT/"docs/line-coverage.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
    raise SystemExit(status)
if __name__=="__main__":main()
