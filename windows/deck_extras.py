"""Bounded local-only features; no paths or window titles are returned to phones."""
import base64, ctypes, hashlib, json, math, os, pathlib, re, struct, subprocess, time
import psutil

ICON_RE=re.compile(r'^[a-f0-9]{24}$')
BACKUP_RE=re.compile(r'^deck-\d{8}-\d{6}-[a-f0-9]{6}$')
PNG=b'\x89PNG\r\n\x1a\n'
MAX_BACKUP=2_000_000

def foreground_exe():
    if os.name!='nt':return None
    try:
        from ctypes import wintypes
        u=ctypes.WinDLL('user32')
        u.GetForegroundWindow.restype=wintypes.HWND
        u.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        pid=wintypes.DWORD()
        u.GetWindowThreadProcessId(u.GetForegroundWindow(),ctypes.byref(pid))
        name=psutil.Process(pid.value).name().lower()
        return name if len(name)<=150 else None
    except (OSError,psutil.Error,ValueError):return None

def safe_num(value,lo=0,hi=1e15):
    return round(value,2) if isinstance(value,(int,float)) and math.isfinite(value) and lo<=value<=hi else None

def rates(previous,current,elapsed):
    if not previous or not current or elapsed<=0:return (None,None)
    return tuple(safe_num(max(0,b-a)/elapsed) for a,b in zip(previous,current))

def performance(previous=None):
    """Counters sampled in the existing monitor loop, not on HTTP requests."""
    now=time.monotonic();old=previous or {}
    def attempt(fn,default=None):
        try:return fn()
        except (OSError,RuntimeError,psutil.Error,AttributeError):return default
    net=attempt(psutil.net_io_counters);io=attempt(psutil.disk_io_counters)
    nc=(net.bytes_recv,net.bytes_sent) if net else None
    dc=(io.read_bytes,io.write_bytes) if io else None
    elapsed=now-old.get('time',now)
    rx,tx=rates(old.get('net'),nc,elapsed);dr,dw=rates(old.get('disk'),dc,elapsed)
    disk=attempt(lambda:psutil.disk_usage(os.environ.get('SystemDrive','C:')+'\\' if os.name=='nt' else '/'))
    freq=attempt(psutil.cpu_freq);uptime=attempt(lambda:max(0,time.time()-psutil.boot_time()))
    return {'cpu_mhz':safe_num(freq.current) if freq else None,'rx_bps':rx,'tx_bps':tx,'disk_read_bps':dr,'disk_write_bps':dw,'disk_pct':safe_num(disk.percent,0,100) if disk else None,'disk_used_gb':safe_num(disk.used/2**30) if disk else None,'disk_total_gb':safe_num(disk.total/2**30) if disk else None,'uptime':safe_num(uptime),'foreground':foreground_exe()}, {'time':now,'net':nc,'disk':dc}

def gpu_details(run,exe,win):
    info={'vram_used_mb':None,'vram_total_mb':None,'gpu_fan_pct':None,'fan_rpm':None}
    if not win:return info
    if exe:
        try:
            result=run([exe,'--query-gpu=memory.used,memory.total,fan.speed','--format=csv,noheader,nounits'],3)
            values=result.stdout.splitlines()[0].split(',')
            for name,value in zip(('vram_used_mb','vram_total_mb','gpu_fan_pct'),values):
                try:info[name]=safe_num(float(value),0,100 if name=='gpu_fan_pct' else 1e6)
                except ValueError:pass
        except Exception:pass
    # The existing temperature query already depends on optional LHM. Query optional fan/VRAM separately, bounded.
    try:
        command="$s=Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor -ErrorAction Stop; $s|Where-Object {$_.SensorType -eq 'Fan' -or ($_.SensorType -eq 'SmallData' -and $_.Identifier -match '/gpu/')}|Select-Object Name,Value|ConvertTo-Json -Compress"
        result=run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],3)
        rows=json.loads(result.stdout);rows=rows if isinstance(rows,list) else [rows]
        fans=[safe_num(r.get('Value'),0,100000) for r in rows if 'fan' in str(r.get('Name','')).lower()]
        info['fan_rpm']=max((v for v in fans if v is not None),default=None)
        for row in rows:
            name=str(row.get('Name','')).lower()
            if 'memory' in name and 'used' in name and info['vram_used_mb'] is None:info['vram_used_mb']=safe_num(row.get('Value'),0,1e6)
            if 'memory' in name and 'total' in name and info['vram_total_mb'] is None:info['vram_total_mb']=safe_num(row.get('Value'),0,1e6)
    except Exception:pass
    return info

def png_bytes(data):
    if not isinstance(data,bytes) or not 33<=len(data)<=180_000 or not data.startswith(PNG) or data[12:16]!=b'IHDR':raise ValueError('Choose a PNG image (maximum 180 KB).')
    w,h=struct.unpack('>II',data[16:24])
    if not(1<=w<=512 and 1<=h<=512):raise ValueError('PNG icons must be at most 512 × 512.')
    return data

def decode_png(encoded):
    if not isinstance(encoded,str) or len(encoded)>240_000:raise ValueError('Icon is too large.')
    try:return png_bytes(base64.b64decode(encoded,validate=True))
    except (ValueError,TypeError):raise ValueError('Invalid PNG icon.') from None

def store_icon(data_dir,data):
    data=png_bytes(data);ident=hashlib.sha256(data).hexdigest()[:24]
    folder=data_dir/'icons';folder.mkdir(parents=True,exist_ok=True)
    p=folder/(ident+'.png')
    if not p.exists():p.write_bytes(data)
    return ident

def custom_icon(data_dir,ident):
    if not isinstance(ident,str) or not ICON_RE.fullmatch(ident):raise ValueError('Invalid icon ID')
    p=data_dir/'icons'/(ident+'.png')
    if not p.is_file() or p.stat().st_size>180_000:raise ValueError('Icon not found')
    return png_bytes(p.read_bytes())

def installed_icon_files(data_dir):
    """Import PNGs the owner copies to the local PC icon folder."""
    folder=data_dir/'icons';folder.mkdir(parents=True,exist_ok=True);out={}
    for p in list(folder.glob('*.png'))[:150]:
        try:
            if not p.is_file() or p.stat().st_size>180_000:continue
            data=png_bytes(p.read_bytes());ident=store_icon(data_dir,data)
            # Name of imported file, never a local path.
            name=p.stem[:50] if not ICON_RE.fullmatch(p.stem) else 'Custom icon '+ident[:6]
            if ident not in out or not ICON_RE.fullmatch(p.stem):out[ident]={'id':ident,'name':name}
        except (OSError,ValueError):continue
    return list(out.values())

def icon_paths(catalog,ids):
    out={}
    for i in ids:
        app=catalog.get(i)
        if not app:continue
        path=app.get('shortcut') or os.path.expandvars(str(app.get('path','')))
        if path:
            import shutil
            p=pathlib.Path(path if pathlib.Path(path).is_file() else shutil.which(path) or path)
            if p.is_file() and p.suffix.lower() in ('.exe','.lnk','.ico','.dll'):out[i]=str(p)
        if i not in out:
            # Configured aliases (e.g. Steam) may also have an installed shortcut.
            name=str(app.get('name','')).casefold()
            for candidate in catalog.values():
                shortcut=candidate.get('shortcut')
                if shortcut and str(candidate.get('name','')).casefold()==name and pathlib.Path(shortcut).is_file():
                    out[i]=shortcut;break
    return out

def extract_icons(paths,script,flags):
    if not paths or os.name!='nt':return {}
    # Pass only a fixed script and locally resolved catalog paths over stdin.
    encoded=base64.b64encode(script.read_text(encoding='utf-8').encode('utf-16-le')).decode()
    try:
        result=subprocess.run(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive','-EncodedCommand',encoded],input=json.dumps(paths),capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=6,creationflags=flags)
        raw=json.loads(result.stdout)
        out={}
        for ident,encoded in raw.items():
            if ident in paths:
                try:out[ident]=base64.b64encode(decode_png(encoded)).decode()
                except ValueError:pass
        return out
    except (OSError,ValueError,AttributeError,subprocess.TimeoutExpired):return {}

def text(value,max_len=80):
    if not isinstance(value,str) or len(value)>max_len:raise ValueError('Invalid backup text')
    return value

def validate_steps(steps,parse_hotkey,available=None):
    if not isinstance(steps,list) or not 1<=len(steps)<=8:raise ValueError('Choose 1–8 macro steps.')
    out=[];wait=0
    for s in steps:
        if not isinstance(s,dict):raise ValueError('Invalid macro step')
        t=s.get('type')
        if t=='app':
            i=text(s.get('id'),200)
            if not i or (available is not None and i not in available):raise ValueError('Macro app is not installed or configured.')
            out.append({'type':t,'id':i})
        elif t=='hotkey':
            k=text(s.get('keys'),80);parse_hotkey(k);out.append({'type':t,'keys':k})
        elif t=='audio':
            v=s.get('volume');i=text(s.get('id','master'),180)
            if not i or type(v) not in (int,float) or not 0<=v<=100:raise ValueError('Invalid macro volume')
            out.append({'type':t,'id':i,'volume':round(v)})
        elif t=='wait':
            ms=s.get('ms')
            if type(ms)!=int or not 100<=ms<=3000:raise ValueError('Delay must be 100–3000 ms.')
            wait+=ms;out.append({'type':t,'ms':ms})
        else:raise ValueError('Unsupported macro step')
    if wait>8000:raise ValueError('Total macro delay must be at most 8 seconds.')
    return out

def validate_layout(raw,parse_hotkey):
    """Return only supported fields; never copy arbitrary phone storage."""
    if not isinstance(raw,dict) or raw.get('version')!=1:raise ValueError('Unsupported layout backup format')
    profiles=raw.get('profiles')
    if not isinstance(profiles,list) or not 1<=len(profiles)<=16:raise ValueError('Invalid profiles')
    clean=[]
    for p in profiles:
        if not isinstance(p,dict):raise ValueError('Invalid profile')
        ident=text(p.get('id'),50);name=text(p.get('name'),50)
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,50}',ident) or not name.strip():raise ValueError('Invalid profile name or ID')
        def tiles(key):
            rows=p.get(key)
            if not isinstance(rows,list) or len(rows)>48:raise ValueError('Too many tiles')
            result=[]
            for t in rows:
                if not isinstance(t,dict):raise ValueError('Invalid tile')
                typ=t.get('type')
                if typ not in ('app','hotkey','macro'):raise ValueError('Invalid tile type')
                tile={'name':text(t.get('name'),80),'icon':text(t.get('icon','keyboard'),30),'type':typ,'wide':t.get('wide') is True,'id':text(t.get('id',''),200),'keys':text(t.get('keys',''),80),'iconMode':t.get('iconMode','auto') if t.get('iconMode') in ('auto','builtin','custom') else 'auto'}
                color=t.get('color')
                if isinstance(color,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',color):tile['color']=color
                ci=t.get('customIcon','')
                tile['customIcon']=ci if isinstance(ci,str) and ICON_RE.fullmatch(ci) else ''
                if typ=='hotkey':parse_hotkey(tile['keys'])
                if typ=='app' and not tile['id']:raise ValueError('App selection is missing')
                if typ=='macro':tile['steps']=validate_steps(t.get('steps'),parse_hotkey)
                result.append(tile)
            return result
        widgets=p.get('widgets')
        valid={'cpu','gpu','ram','vram','clock','network','disk','uptime','fans'}
        if not isinstance(widgets,list) or len(widgets)>len(valid):raise ValueError('Invalid widgets')
        seen=set();w=[]
        for x in widgets:
            if not isinstance(x,dict) or x.get('id') not in valid or x['id'] in seen:raise ValueError('Invalid widget')
            seen.add(x['id']);w.append({'id':x['id'],'wide':x.get('wide') is True})
        rules=p.get('rules',[])
        if not isinstance(rules,list) or len(rules)>16:raise ValueError('Invalid profile rules')
        rules=[text(r,150).lower() for r in rules]
        if any(not re.fullmatch(r'[^/\\:]+\.exe',r) for r in rules):raise ValueError('Profile rules require executable names only')
        clean.append({'id':ident,'name':name,'apps':tiles('apps'),'custom':tiles('custom'),'widgets':w,'rules':rules})
    ids=[p['id'] for p in clean]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate profile ID')
    prefs=raw.get('settings',{});prefs=prefs if isinstance(prefs,dict) else {}
    settings={k:prefs[k] for k in ('haptic','awake','reconnect','autoProfiles','realIcons') if type(prefs.get(k)) is bool}
    if prefs.get('ambient') in (0,30,60,120,300):settings['ambient']=prefs['ambient']
    if prefs.get('wallpaper') in ('plain','blue','purple','green'):settings['wallpaper']=prefs['wallpaper']
    if isinstance(prefs.get('accent'),str) and re.fullmatch(r'#[0-9a-fA-F]{6}',prefs['accent']):settings['accent']=prefs['accent']
    return {'version':1,'profiles':clean,'manualId':raw.get('manualId') if raw.get('manualId') in ids else ids[0],'settings':settings}
