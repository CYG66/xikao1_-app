"""Build a conservative per-case status report from the frozen markdown corpus."""
import argparse, json, re
from pathlib import Path

def parse(path):
    rows=[]; group=None
    for line in path.read_text(encoding='utf-8').splitlines():
        m=re.match(r'\|\s*([ABCD]\d+)\s*\|\s*(.*?)\s*\|', line)
        if m:
            rows.append({'id':m.group(1),'message':m.group(2),'status':'not_run','evidence':None})
    return rows

def main():
    p=argparse.ArgumentParser(); p.add_argument('--corpus',required=True); p.add_argument('--output',required=True)
    a=p.parse_args(); rows=parse(Path(a.corpus))
    grouped={k:[r for r in rows if r['id'].startswith(k)] for k in 'ABCD'}
    report={'corpus':str(Path(a.corpus).resolve()),'groups':grouped,
            'scope':'Deprecated historical status scaffold; inventories prompts only, never assigns scores. Use frozen run results and independent verification.',
            'summary':{k:{s:sum(r['status']==s for r in v) for s in ('passed','clarified','failed','not_run')} for k,v in grouped.items()}}
    out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report['summary'],ensure_ascii=False))
if __name__=='__main__': main()
