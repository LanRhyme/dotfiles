"""Nexus Tailscale panel. Only return display data, never raw preferences or auth URLs."""
import datetime as dt
import ipaddress
import hashlib
import json
import re
import socket
import subprocess as sp
from urllib.parse import urlsplit
from pathlib import Path
import os
import fcntl

def state(obj):
    backend=obj.get("BackendState")
    if backend=="Running":
        return "online" if (obj.get("Self") or {}).get("Online") else "offline"
    return {"Stopped":"stopped","NeedsLogin":"login","NeedsMachineAuth":"login",
            "Starting":"starting","NoState":"starting"}.get(backend,"missing")

def brief():
    try:
        data=sp.check_output(["tailscale","status","--json"],stderr=sp.DEVNULL,timeout=5)
        obj=json.loads(data)
        peers=sorted((p.get("ID",""),bool(p.get("Online")),bool(p.get("ExitNode")),
                      bool(p.get("ExitNodeOption"))) for p in (obj.get("Peer") or {}).values())
        snapshot=(peers,obj.get("Health"),address(obj))
        print(state(obj)+"|"+hashlib.sha256(repr(snapshot).encode()).hexdigest()[:12])
    except (OSError,ValueError,sp.SubprocessError):
        print("missing")

def address(obj):
    for value in obj.get("TailscaleIPs") or []:
        try: return str(ipaddress.ip_address(value))
        except ValueError: pass
    return ""

def last_seen(value):
    try:
        t=dt.datetime.fromisoformat(value)
        if t.year>1970: return t.astimezone().strftime("%m-%d %H:%M")
    except (ValueError,TypeError): pass
    return "未知"

def proxy():
    try:
        with socket.create_connection(("127.0.0.1",7890),1): return True
    except OSError: return False

def local_target(handler):
    try:
        target=urlsplit(handler.get("Proxy",""))
        if target.hostname in ("127.0.0.1","localhost","::1"):
            return "本机端口 "+str(target.port or (443 if target.scheme=="https" else 80))
    except ValueError: pass
    return "已配置转发"

def render(api):
    group,row,action,service,require,read,run,Problem=[api[k] for k in
        ("group","row","action","service","require","read","run","Problem")]
    def query(*args):
        try: return json.loads(read("tailscale",*args) or "{}") or {}
        except ValueError: return {}
    def ts(*args,timeout=15):
        try: return run("tailscale",*args,timeout=timeout)
        except (Problem,sp.SubprocessError,OSError):
            raise Problem("Tailscale 未完成操作，请刷新检查连接、登录状态或权限") from None
    def copy(ip):
        def perform():
            sp.run(["wl-copy","--type","text/plain"],input=ip.encode(),stdout=sp.DEVNULL,
                   stderr=sp.DEVNULL,check=True,timeout=4)
            return "已复制 "+ip
        return action("复制 IP","ts-copy:"+ip,perform)
    def connection(verb):
        def perform():
            with open(Path(os.environ["XDG_RUNTIME_DIR"])/"tailscale-link.lock","a") as lock:
                try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError: raise Problem("看门狗正在恢复连接，请稍后刷新")
                require(state(query("status","--json"))==mode)
                if verb!="down": require(proxy(),"请先启动 FlClash 本地代理")
                if verb!="up": ts("down")
                if verb!="down":
                    try: ts("up",timeout=45)
                    except Problem: raise Problem("连接请求失败，请刷新检查当前状态，必要时手动连接") from None
                return "已断开，自动恢复暂停" if verb=="down" else "已请求连接，正在同步网络状态"
        title={"up":"连接","down":"断开","retry":"重连"}[verb]
        prompt="" if verb=="up" else title+"会中断远程连接和 Serve 访问，确认继续？"
        return action(title,"ts-"+verb,perform,prompt)
    def diagnose():
        report=json.loads(ts("netcheck","--format=json",timeout=28))
        enabled=[k for k in ("UDP","IPv4","IPv6") if report.get(k)]
        return "已检测到 "+("、".join(enabled) or "无可用协议")+"  ·  "+("本机代理可达" if proxy() else "本机代理不可达")
    def ping(ip):
        def perform():
            try:
                result=sp.run(["tailscale","ping","--c=3","--timeout=2s",ip],capture_output=True,
                              text=True,timeout=10)
            except sp.TimeoutExpired: return "设备未响应，请检查对端网络"
            replies=re.findall(r"via (.+?) in ([\d.]+(?:ms|µs|s))",result.stdout)
            if not replies: return "设备未响应或无法判定路径"
            route,delay=replies[-1]
            kind="中继" if re.search("derp|relay",route,re.I) else "直连"
            return f"{ip}  ·  {kind}  ·  {delay}"
        return action("测速","ts-ping:"+ip,perform)
    def change(label,flag,val,warning):
        arg="--"+flag+"="+val
        def perform():
            ts("set",arg)
            return "已提交修改，请核对当前状态"
        return action(label,"ts-set:"+arg,perform,warning)
    def option(name,pref,flag,tip):
        if not isinstance(prefs.get(pref),bool): return
        yes=prefs[pref]
        row(name,("已启用" if yes else "未启用")+"  ·  "+tip,
            [change("关闭" if yes else "启用",flag,"false" if yes else "true","修改"+name+"，"+tip+"，确认继续？")],symbol="tune")
    obj=query("status","--json")
    mode=state(obj)
    me=obj.get("Self") or {}
    local=address(me) or address(obj)
    names={"online":"已连接","offline":"控制服务器失联","stopped":"已断开","login":"需要登录或审批",
           "starting":"正在连接","missing":"无法读取服务"}
    buttons=[]
    if mode in ("online","offline"): buttons=[connection("retry"),connection("down")]
    if mode=="stopped": buttons=[connection("up")]
    row(names[mode],(me.get("HostName") or "本机")+"  ·  "+(obj.get("Version") or "").split("-")[0],
        buttons,hero=True,symbol="hub")
    if local: row("本机地址",local,[copy(local)],symbol="computer")
    if not obj:
        service("tailscaled.service","Tailscale 系统服务",True)
        return
    peers=list((obj.get("Peer") or {}).values())
    group(f"我的设备  ·  {sum(bool(p.get('Online')) for p in peers)} / {len(peers)} 在线")
    aliases=dict(re.findall(r'"([0-9.]+):5555"\s*#\s*([^\n]+)',api['file'](Path.home()/".local/bin/adb-autoconnect.sh")))
    if not peers: row("没有可见设备","连接后刷新设备列表",symbol="devices")
    for p in sorted(peers,key=lambda v:not v.get("Online")):
        ip=address(p)
        name=aliases.get(ip) or p.get("HostName") or "未知设备"
        online=bool(p.get("Online"))
        status="在线" if online else "离线 · 最后在线 "+last_seen(p.get("LastSeen"))
        if online and p.get("Active") and p.get("CurAddr"): status+=" · 直连"
        if online and p.get("Active") and not p.get("CurAddr") and p.get("Relay"):
            status+=" · 通过测速确认路径"
        controls=[copy(ip)] if ip else []
        if ip and online and mode=="online": controls.append(ping(ip))
        icon="tablet_android" if "pad" in name.lower() else "smartphone" if ip in aliases or p.get("OS") in ("android","iOS") else "devices"
        row(name,ip+"\n"+status,controls,symbol=icon)
    group("连接诊断")
    row("本机代理","FlClash  ·  7890 "+("可达" if proxy() else "未监听"),
        [action("网络检测","ts-check",diagnose)],symbol="network_check")
    for warning in obj.get("Health") or []:
        msg="NetworkManager 与系统 DNS 配合异常，MagicDNS 可能无法解析" if "resolved" in warning else re.sub(r"https?://\S+","",warning)[:180]
        row("健康提示",msg,symbol="info")
    service("tailscale-watchdog.service","断线自动恢复")
    row("自动恢复策略","切网后等待 12 秒再检查，连续确认本机失联才重连，主动断开时不干预",symbol="schedule")
    group("DNS 与路由")
    prefs=query("debug","prefs")
    if not prefs: row("无法读取网络偏好","请检查本机操作权限")
    option("接受 Tailscale DNS","CorpDNS","accept-dns","影响本机解析，MagicDNS 还需组网端启用")
    option("接受子网路由","RouteAll","accept-routes","影响受管子网的流量路径")
    chosen=next((p for p in peers if p.get("ExitNode")),None)
    exit_on=bool(chosen or obj.get("ExitNodeStatus") or prefs.get("ExitNodeID") or prefs.get("ExitNodeIP"))
    available=[p for p in peers if p.get("ExitNodeOption") and p.get("Online") and address(p)]
    desc=((chosen or {}).get("HostName") or "已选择节点") if exit_on else ("未启用" if available else "暂无在线可用节点")
    row("出口节点",desc,[change("停用","exit-node","","停止通过出口节点访问互联网？")] if exit_on else [],symbol="public")
    if exit_on: option("允许访问局域网","ExitNodeAllowLANAccess","exit-node-allow-lan-access","控制使用出口时的本地访问")
    for p in available:
        if p.get("ExitNode"): continue
        ip=address(p)
        row(p.get("HostName") or ip,ip,[change("使用","exit-node",ip,"互联网流量将经过 "+ip+"，可能影响代理和局域网连接，确认继续？")],symbol="router")
    group("Serve · 本机映射")
    serve=query("serve","status","--json")
    if not serve.get("Web"): row("暂无可读的 Web 映射","仅展示本机已配置的服务")
    for domain,web in (serve.get("Web") or {}).items():
        for path,handler in (web.get("Handlers") or {}).items():
            row(domain+path,local_target(handler),symbol="lan")

if __name__=="__main__": brief()
