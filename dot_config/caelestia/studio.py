"""Local usage metadata and scoped device operations only."""
import json
import os
import re
import subprocess as sp
import sys
import tempfile
import time
import uuid
from pathlib import Path

import workbench as dev

HOME = Path.home()
def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(args, cwd=HOME, data=None, timeout=12):
    return sp.run(args, cwd=cwd, input=data, capture_output=True, timeout=timeout,
                  text=True, errors='replace')


def device(req):
    index=req['index']
    require(isinstance(index,int) and 0<=index<len(dev.DEVICES),'请选择已知设备')
    model,ip,usb,remote=dev.DEVICES[index]
    rows=dev.inventory()
    if req['action']=='reconnect':
        if remote in rows and rows[remote][0]=='device':
            return {'notice':'远程 ADB 已连接'}
        if index==0:
            require('127.0.0.1:15555' in dev.read('ss','-Hltn','sport = :15555'), '请等待手机 SSH 隧道重连')
        r=run(['adb','connect',remote],timeout=18)
        require(r.returncode==0 and 'connected to' in r.stdout,'连接未建立，请检查调试授权与网络')
        return {'notice':'已请求连接，请刷新状态'}
    serial=next((s for s in (usb,remote) if rows.get(s,[''])[0]=='device' and
                 ('model:'+model in rows[s] or 'device:'+model in rows[s])),None)
    require(serial,'ADB 未连接或设备型号不符')
    base=['adb','-s',serial]
    if model=="mondrian":
        require(run([*base,"shell","dumpsys window | grep mCurrentFocus >/dev/null"]).returncode==0,"无法确认设备前台状态")
    if req['action']=='ping':
        t=time.monotonic()
        r=run([*base,'shell','getprop','ro.product.model'],timeout=7)
        require(r.returncode==0 and r.stdout.strip(),'设备没有响应')
        return {'notice':('USB' if serial==usb else '远程')+' ADB 往返 %d ms'%round((time.monotonic()-t)*1000)}
    path=req['path'].strip()
    if req['action']=='pull':
        require(re.fullmatch(r'[\w][\w .()-]{0,149}',path),'只填 Download 内的单个文件名')
        import shlex
        src='/sdcard/Download/'+path
        q=shlex.quote(src)
        require(run([*base,'shell',f'test -f {q} && ! test -L {q}']).returncode==0,'找不到该普通文件')
        dst=Path(tempfile.mkdtemp(prefix='device-',dir=HOME/'tmp'))
        r=run([*base,'pull',src,str(dst)],timeout=180)
        msg='已接收到 ~/tmp/'+dst.name+'/'+path
    else:
        require(req['action']=='push','不支持此操作')
        src=Path(path).expanduser().resolve()
        require(src.is_relative_to(HOME) and src.is_file() and
                not any(x.startswith('.') for x in src.relative_to(HOME).parts)
                and re.fullmatch(r'[\w][\w .()-]{0,149}',src.name),'请选择家目录内的非隐藏普通文件，文件名仅限文字、数字、空格和 ._()-')
        dst='/sdcard/Download/PC-'+uuid.uuid4().hex[:8]
        require(run([*base,'shell','mkdir',dst]).returncode==0,'无法新建设备接收目录')
        r=run([*base,'push',str(src),dst+'/'],timeout=180)
        msg='已发送到 '+dst
    require(r.returncode==0,'传输失败，请检查空间和权限')
    return {'notice':msg}


def main(req):
    op=req['op']
    if op=='clipboard':
        from cliplink import preferences
        return preferences(req)
    if op=='stats':
        from usage_studio import stats
        return stats()
    if op=='device':
        return device(req)
    raise ValueError('不支持此操作')


if __name__=='__main__':
    os.umask(0o077)
    try:
        out=main(json.load(sys.stdin))
    except sp.TimeoutExpired:
        out={'error':'操作超时，请先核对状态再重试'}
    except ValueError as e:
        out={'error':str(e)}
    except Exception:
        out={'error':'暂时不能完成，请检查本地服务和输入'}
    print(json.dumps(out,ensure_ascii=False))
