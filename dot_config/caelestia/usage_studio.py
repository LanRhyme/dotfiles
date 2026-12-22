"""Local metadata snapshots only. Never fetch account credentials or prompts."""
from collections import Counter
from datetime import datetime as DT, timedelta
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time

H = Path.home()
CACHE = H/'.cache/caelestia/workbench'
DAYS = [(DT.now()-timedelta(days=i)).date().isoformat() for i in reversed(range(7))]


def load(p):
    try:
        return json.loads(p.read_text())
    except (ValueError,OSError):
        return {}


def db(p):
    return sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=.2)


def fmt(t):
    return DT.fromtimestamp(t).strftime('%m/%d %H:%M') if t else ''


def codex(rows, quotas):
    state=H/'.codex'
    with db(state/'state_5.sqlite') as conn:
        files=conn.execute('SELECT rollout_path,model FROM threads WHERE updated_at>=?',
                           (DT.fromisoformat(DAYS[0]).timestamp(),)).fetchall()
    CACHE.mkdir(mode=0o700,parents=True,exist_ok=True)
    cache=load(CACHE/'usage.json')
    current={}
    latest=0
    for name,model in files:
        path=Path(name).resolve()
        if not path.is_relative_to(state) or not path.is_file() or path.suffix!='.jsonl':
            continue
        st=path.stat()
        key=str(st.st_ino)
        item=cache.get(key,{})
        if item.get('offset',0)>st.st_size or (item.get('offset')==st.st_size and item.get('stamp')!=st.st_mtime_ns):
            item={}
        if st.st_size>item.get('offset',0):
            offset=item.get('offset',0)
            with path.open('rb') as f:
                f.seek(st.st_size-1)
                end=st.st_size
                if f.read(1)!=b'\n':
                    f.seek(max(offset,st.st_size-1048576))
                    chunk=f.read(st.st_size-f.tell())
                    end=max(offset,st.st_size-len(chunk)+chunk.rfind(b'\n')+1)
                f.seek(offset)
                # Filter by event header before decoding any JSON.
                proc=subprocess.Popen(['head','-c',str(end-offset)],stdin=f,stdout=subprocess.PIPE)
                result=subprocess.run(['rg','--no-config','-a','--max-columns','32768',
                    r'^\{"timestamp":"[^"]+",("ordinal":\d+,)?"type":"event_msg","payload":\{"type":"token_count"'],
                    stdin=proc.stdout,stdout=subprocess.PIPE)
                proc.stdout.close()
                if proc.wait() or result.returncode>1:
                    continue
            totals=item.setdefault('days',{})
            for line in result.stdout.splitlines():
                try:
                    event=json.loads(line)
                    payload=event['payload']
                    t=DT.fromisoformat(event['timestamp'])
                    at=t.timestamp()
                    day=t.astimezone().date().isoformat()
                    limits=payload.get('rate_limits') or {}
                    if limits.get('limit_id') in ('codex',None) and limits.get('primary'):
                        item['quotas']=[{k:v.get(k) for k in ('used_percent','window_minutes','resets_at')}
                                        for v in [limits['primary'],limits.get('secondary')] if v]
                        item['at']=at
                    info=payload.get('info') or {}
                    total=(info.get('total_token_usage') or {}).get('total_tokens')
                    if total is None or total==item.get('previous'):
                        continue
                    last=(info.get('last_token_usage') or {}).get('total_tokens')
                    delta=total-item.get('previous',0)
                    item['previous']=total
                    value=delta if delta>0 and 'seen' in item else last
                    item['seen']=True
                    if day in DAYS and value:
                        totals[day]=totals.get(day,0)+value
                except (ValueError,KeyError,TypeError):
                    continue
            item.update(offset=end,stamp=st.st_mtime_ns)
        current[key]=item
        for day,n in item.get('days',{}).items():
            rows.append((day,model or 'Codex',n))
        if item.get('at',0)>latest:
            latest=item['at']
            quotas.clear()
            for q in item['quotas']:
                mins=q['window_minutes'] or 0
                name='每周' if mins==10080 else ('%g 小时'%(mins/60) if mins else '账户')
                if q['used_percent'] is not None:
                    quotas.append((name,100-q['used_percent'],q['resets_at']))
    with tempfile.NamedTemporaryFile(mode='w',dir=CACHE,delete=False) as tmp:
        json.dump(current,tmp)
    os.replace(tmp.name,CACHE/'usage.json')
    return latest


def dsh(rows, quotas):
    data=load(H/'.dsh/.dsh-usage-stats.json')
    for day,models in data.get('byDayModels',{}).items():
        if day in DAYS:
            for name,m in models.items():
                rows.append((day,name,(m.get('input') or 0)+(m.get('output') or 0)))
    return (data.get('updatedAt') or 0)/1000


def agy(rows, quotas):
    since=0
    base=H/'.gemini/antigravity/sidecar_data/antigravity-pulse/panel/data/usage-v1'
    for p in base.glob('**/.usage-index-v1.sqlite'):
        with db(p) as c:
            rows.extend(c.execute('SELECT day,model,sum(total) FROM (SELECT day,model,account,request_id,max(total) total FROM source_rows WHERE day>=? GROUP BY day,model,account,request_id) GROUP BY day,model',(DAYS[0],)))
            since=max(since,p.stat().st_mtime)
    last=0
    for p in (H/'.gemini/antigravity-cli/antigrative-dashboard-data/conversations').glob('*.json'):
        d=load(p)
        since=max(since,(d.get('lastSeen') or 0)/1000)
        for day,vals in d.get('days',{}).items():
            for name,m in vals.get('models',{}).items():
                rows.append((day,name,m['input']+m['output']))
        q=d.get('quotas') or {}
        if q.get('savedAt',0)>last:
            last=q['savedAt']
            quotas.clear()
            for v in q.get('items',[]):
                if v.get('remaining') is not None:
                    quotas.append((v['id'],v['remaining'],(v.get('resetTime') or 0)/1000))
    if time.time()-last/1000>86400:
        quotas.clear()
    return since


def stats():
    channels=[]
    now=time.time()
    for name,reader in [('Codex',codex),('DSH',dsh),('Antigravity',agy)]:
        rows,quotas=[],[]
        try:
            last=reader(rows,quotas)
        except (sqlite3.Error,OSError,KeyError,TypeError,ValueError,AttributeError):
            last=0
        byday,models=Counter(),Counter()
        for day,m,n in rows:
            if day in DAYS and n:
                byday[day]+=n
                models[m]+=n
        valid=[dict(name=title,remaining=round(max(0,min(100,remain)),1),reset=fmt(reset))
               for title,remain,reset in quotas if reset and reset>now and last and now-last<86400]
        channels.append(dict(name=name,updated=fmt(last),stale=not last or now-last>86400,
                             quotas=valid,days=[byday[d] for d in DAYS],today=byday.get(DAYS[-1]),
                             models=[dict(name=m,value=n) for m,n in models.most_common()]))
    return dict(sources=channels,dates=[d[5:].replace('-','/') for d in DAYS])
