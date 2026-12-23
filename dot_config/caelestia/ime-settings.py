"""Local Nexus IME page. Pass drafts via stdin, never in argv."""
import os,sys,json,subprocess as sp,fcntl,re,stat,tempfile,shutil,time
from pathlib import Path as P
H=P.home()
R=H/'.local/share/fcitx5/rime'
C=H/'.config/fcitx5/conf'
T=H/'.local/state/caelestia/ime-phrases.tsv'
S=H/'.local/share/chezmoi'
A=R/'default.custom.yaml'
B=R/'rime_ice.custom.yaml'
F=C/'classicui.conf'
I=C/'rime.conf'
sources={p:S/'dot_local/share/fcitx5/rime'/p.name for p in (A,B)}
sources.update({p:S/'dot_config/private_fcitx5/private_conf'/('private_'+p.name) for p in (F,I)})
codes=['ojt','omt','ozt','osj','ohf','oyx','oqm','odz']
class Error(Exception):pass
def check(x,msg='配置已变化，请刷新后重试'):
    if not x:raise Error(msg)
def atomic(p,data):
    check(p.is_file() and not p.is_symlink())
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as out:
        tmp=P(out.name)
        os.fchmod(out.fileno(),stat.S_IMODE(p.stat().st_mode))
        out.write(data)
    try:tmp.replace(p)
    finally:tmp.unlink(missing_ok=True)
def run(*args,timeout=15):
    return sp.run(args,check=True,stdout=sp.PIPE,stderr=sp.DEVNULL,timeout=timeout,text=True).stdout.strip()
def restart():
    run('systemctl','--user','restart','app-org.fcitx.Fcitx5@autostart.service')
    for _ in range(70):
        try:
            schema=run('busctl','--user','call','org.fcitx.Fcitx5','/rime','org.fcitx.Fcitx.Rime1','GetCurrentSchema')
            if schema not in ('','s ""'):return
        except sp.CalledProcessError:pass
        time.sleep(.2)
    raise Error('Rime 没有启动')
def apply(old,new):
    pairs={}
    for p,text in new.items():
        if text==old[p]:continue
        if p in sources:
            src=sources[p]
            check(src.read_text()==old[p],'本地配置与 chezmoi 有差异，已停止写入')
            pairs[src]=(src.read_bytes(),text.encode())
        pairs[p]=(old[p].encode(),text.encode())
    if A in pairs or B in pairs:
        import yaml
        with tempfile.TemporaryDirectory(dir=H/'tmp',prefix='ime-build-') as tmp:
            d=P(tmp)
            for p in R.glob('*.yaml'):shutil.copy2(p,d/p.name)
            for name in ('build','cn_dicts','en_dicts','others'):
                shutil.copytree(R/name,d/name)
            for p in (A,B):
                if p in pairs:(d/p.name).write_text(new[p])
            run('rime_deployer','--build',d,'/usr/share/rime-data',d/'build',timeout=60)
            for name in ('default.yaml','rime_ice.schema.yaml'):
                p=R/'build'/name
                result=(d/'build'/name).read_bytes()
                data=yaml.safe_load(result)
                check(data['menu']['page_size']==int(re.search(r'page_size: (\d+)',new[A])[1]))
                if name=='rime_ice.schema.yaml':
                    check('lua_translator@*nexus_phrases' in data['engine']['translators'])
                    check(next(s for s in data['switches'] if s['name']=='zh2en')['reset']==int(re.search(r'name: zh2en\n.*\n\s+reset: (\d)',new[B])[1]))
                pairs[p]=(p.read_bytes(),result)
    written=[]
    reload=any(p in pairs for p in (A,B,I))
    def refresh():
        if reload:restart()
        elif F in pairs:run('busctl','--user','call','org.fcitx.Fcitx5','/controller','org.fcitx.Fcitx.Controller1','ReloadAddonConfig','s','classicui')
    try:
        for p,(a,b) in pairs.items():
            check(p.read_bytes()==a)
            atomic(p,b);written.append(p)
        refresh()
    except Exception:
        for p in reversed(written):atomic(p,pairs[p][0])
        refresh()
        raise Error('应用失败，已恢复原配置')
def page(req=None):
    rows=[];v={};spec={}
    old={p:p.read_text() for p in [A,B,F,I,T]}
    def group(label):rows.append(dict(kind='group',label=label))
    def row(k,label,value,note='',opts=None,bounds=None):
        kind='choice' if opts else 'step' if bounds else 'toggle' if type(value)==bool else 'phrase'
        lo,hi=bounds or (0,0)
        rows.append(dict(kind=kind,key=k,label=label,note=note,options=opts or [],lo=lo,hi=hi))
        v[k]=value;spec[k]=(kind,opts,lo,hi)
    def get(p,pattern):return re.search(pattern,old[p],re.M)[1]
    group('候选框')
    font,size=get(F,r'^Font="(.+)"$').rsplit(' ',1)
    row('font','候选字体',font,opts=[['Noto Sans CJK SC','Noto 黑体'],['Noto Serif CJK SC','Noto 宋体'],['Sans','系统']])
    row('size','字号',int(size),bounds=(10,20))
    row('count','每页候选数',int(get(A,r'page_size: (\d+)')),bounds=(3,9))
    row('vert','竖排候选',get(F,r'^Vertical Candidate List=(\w+)')=='True')
    row('wheel','滚轮翻页',get(F,r'^WheelForPaging=(\w+)')=='True')
    group('输入习惯')
    row('scope','中英文记忆',get(I,r'^InputState=(\w+)'),opts=[['Program','按应用'],['All','全局'],['No','独立会话']])
    for k,label,pattern in [('shift','左右 Shift',r'Shift_L: (\w+)'),('caps','CapsLock',r'Caps_Lock: (\w+)')]:
        opts=[['commit_code','保留原文'],['commit_text','提交候选']]
        if k=='shift':opts.append(['inline_ascii','临时英文'])
        row(k,label,get(A,pattern),opts=opts)
    row('eng','冲突英文降权',get(B,r'reduce_english_filter/mode: (\w+)')=='all','仅调整冲突词表中的英文候选')
    row('tips','易错字读音提示','    - lua_filter@*corrector' in old[B],'保留拼写容错和简拼')
    row('trans','默认显示汉英释义',get(B,r'name: zh2en\n.*\n\s+reset: (\d)')=='1','Ctrl + Alt + Y 临时切换')
    group('动态短语 · 输入编码后按空格选用')
    rows.append(dict(kind='info',label='可用变量',value='{日期}  {星期}  {时间}  {明天}  {昨天}',note='只在本机保存，留空即停用',icon='calendar_month'))
    phrases=dict(line.split('\t',1) for line in old[T].splitlines() if line)
    check(set(phrases)<=set(codes))
    for code,name in zip(codes,['今天','明天','昨天','日期时间','快捷回复','邮箱','签名','自定义']):
        row(code,code+'  ·  '+name,phrases.get(code,''),'输入文本或组合变量')
    if not req:return dict(values=v,rows=rows)
    changes=req['changes']
    check(changes and changes.keys()<=v.keys())
    for k,x in changes.items():
        kind,opts,lo,hi=spec[k]
        check(req['expected'][k]==v[k])
        if opts:check(x in [o[0] for o in opts])
        elif kind=='step':check(type(x)==int and lo<=x<=hi)
        elif kind=='toggle':check(type(x)==bool)
        else:check(type(x)==str and len(x)<=160 and all(c.isprintable() or c=='　' for c in x),'短语请使用不超过 160 字的单行文本')
    v.update(changes)
    new=old.copy()
    def replace(p,regex,value):
        new[p],count=re.subn(regex,lambda m:m[1]+str(value),new[p],flags=re.M)
        check(count==1)
    replace(F,r'^(Font=).+$','"'+v['font']+' '+str(v['size'])+'"')
    replace(F,r'^(Vertical Candidate List=)\w+',v['vert'])
    replace(F,r'^(WheelForPaging=)\w+',v['wheel'])
    replace(I,r'^(InputState=)\w+',v['scope'])
    replace(A,r'(page_size: )\d+',v['count'])
    for name,key in [('Shift_L','shift'),('Shift_R','shift'),('Caps_Lock','caps')]:
        replace(A,'('+name+r': )\w+',v[key])
    replace(B,r'(reduce_english_filter/mode: )\w+','all' if v['eng'] else 'none')
    replace(B,r'(name: zh2en\n.*\n\s+reset: )\d',int(v['trans']))
    if 'tips' in changes:
        new[B]=new[B].replace('    - lua_filter@*corrector\n','').replace('  translator/spelling_hints: 0\n','')
        if v['tips']:new[B]=new[B].replace('  engine/filters:\n','  engine/filters:\n    - lua_filter@*corrector\n')
        else:new[B]+='  translator/spelling_hints: 0\n'
    if set(codes)&changes.keys():new[T]=''.join(k+'\t'+v[k]+'\n' for k in codes if v[k].strip())
    apply(old,new)
    return page()
if __name__=='__main__':
    if sys.argv[-1]=='save':
        payload=sys.stdin.buffer.readline(65536)
        proc=sp.run([sys.executable,'-B',__file__,'worker'],input=payload,stdout=sp.PIPE,start_new_session=True)
        sys.stdout.buffer.write(proc.stdout)
    else:
        try:
            with open(P(os.environ['XDG_RUNTIME_DIR'])/'nexus-ime.lock','a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX if sys.argv[-1]=='worker' else fcntl.LOCK_SH)
                result=page(json.loads(sys.stdin.readline()) if sys.argv[-1]=='worker' else None)
        except Error as e:result={'error':str(e)}
        except Exception:result={'error':'无法读取或应用输入法设置，请检查本地配置'}
        print(json.dumps(result,ensure_ascii=False))
