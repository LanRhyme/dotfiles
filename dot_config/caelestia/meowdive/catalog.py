"""Read the local Go catalog. Routes are fixed here, never taken from client input."""
import json, os, re, sys, tempfile
from pathlib import Path

DEFAULT = 'deepseek-v4.1-flash'
CACHE = Path(os.getenv('XDG_CACHE_HOME') or Path.home()/'.cache')/'opencode/models.json'
PREFS = Path(os.getenv('XDG_STATE_HOME') or Path.home()/'.local/state')/'caelestia/meowdive.json'
ROUTES = {
    ('openai/v1','@ai-sdk/openai-compatible'): 'chat',
    ('openai/v1','@ai-sdk/openai'): 'responses',
    ('anthropic/v1','@ai-sdk/anthropic'): 'messages',
    ('google/v1beta','@ai-sdk/google'): 'google',
}
BACKUP = {DEFAULT:'DeepSeek V4.1 Flash 1214', DEFAULT+'-fast':'DeepSeek V4.1 Flash 1214 Fast',
          'kimi-k3':'Kimi K3', 'glm-5.4':'GLM-5.4', 'minimax-m4':'MiniMax M4'}

def read(path):
    try:
        obj=json.loads(path.read_text())
        if isinstance(obj,dict): return obj
    except (OSError,ValueError): pass
    return {}

def catalog(*, tool_models=None):
    go=read(CACHE).get('opencode-go')
    rows=go.get('models') if isinstance(go,dict) else None
    if not isinstance(rows,dict) or not rows:
        return {i:(name,'chat') for i,name in BACKUP.items()},True
    out={}
    for i,row in rows.items():
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}',i) or not isinstance(row,dict): continue
        if row.get('status')=='deprecated' or 'contributor' in i: continue
        media=row.get('modalities') or {}
        if 'image' not in media.get('input',[]) or 'text' not in media.get('output',[]): continue
        cfg=row.get('provider') or {}
        api=cfg.get('api',go.get('api',''))
        if not api.startswith('https://opencode.ai/inference/go/'): continue
        route=ROUTES.get((api.split('/go/')[1].rstrip('/'),cfg.get('npm',go.get('npm','@ai-sdk/openai-compatible'))))
        if route=='chat' and row.get('tool_call') is True and tool_models is not None:
            tool_models.add(i)
        if route: out[i]=(str(row.get('name') or i)[:96],route)
    return out,False

def main():
    models,fallback=catalog()
    prefs=read(PREFS)
    if sys.argv[1:]==['save']:
        data=json.load(sys.stdin)
        if data.get('model') in models: prefs['model']=data['model']
        prefs['favorites']=[i for i in data['favorites'] if isinstance(i,str) and re.fullmatch('[a-zA-Z0-9_.-]{1,100}',i)]
        prefs['go']=bool(data['go'])
        if data.get('view') in ('screen','off','region'): prefs['view']=data['view']
        PREFS.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile('w',dir=PREFS.parent,delete=False) as f:
            json.dump(prefs,f)
        os.replace(f.name,PREFS)
        return
    chosen=prefs.get('model',DEFAULT)
    if chosen not in models: chosen=DEFAULT if DEFAULT in models else ''
    print(json.dumps(dict(view=prefs.get('view','screen'),models={i:v[0] for i,v in models.items()},fallback=fallback,model=chosen,
                          go=prefs.get('go',True),favorites=prefs.get('favorites',[])),ensure_ascii=False))

if __name__=='__main__': main()
