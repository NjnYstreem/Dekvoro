"""Dekvoro USB host. Run at ordinary user privilege; no network listener beyond loopback."""
import argparse, asyncio, base64, ctypes, datetime, hashlib, hmac, json, math, os, pathlib, queue, re, secrets, shutil, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from contextlib import contextmanager
import psutil
import deck_extras as extras

HERE=pathlib.Path(__file__).resolve().parent
WEB=HERE.parent/'web'/'index.html'
BRAND_ICON=HERE.parent/'assets'/'dekvoro-icon.png'

def data_directory(root):
    # Existing installations keep their old configuration, pairing and backups.
    current=root/'Dekvoro';legacy=root/'YstreemDeck'
    return legacy if legacy.is_dir() and not current.exists() else current

DATA=data_directory(pathlib.Path(os.environ.get('LOCALAPPDATA',str(HERE))))
CONFIG=DATA/'config.json'
PAIR=DATA/'pair.json'
PORT=8767
PROTOCOL=1
# Keep the Android application ID stable so old signed APKs can upgrade in place.
PACKAGE='com.ystreem.deck'
STOP=threading.Event()
LOCK=threading.RLock()
INPUT_LOCK=threading.Lock()
DISCORD_LOCK=threading.Lock()
DISCORD_BRIDGE_LOCK=threading.Lock()
DISCORD_BRIDGE=None
DISCORD_BRIDGE_LINES=None
DISCORD_DIRECT_COOLDOWN=0.0
CONFIG_LOCK=threading.RLock()
AUDIO_LOCK=threading.Lock()
MEDIA_LOCK=threading.Lock()
MEDIA_BRIDGE_LOCK=threading.Lock()
MEDIA_BRIDGE=None
MEDIA_BRIDGE_LINES=None
MEDIA_BRIDGE_COOLDOWN=0
APPS_LOCK=threading.Lock()
APPS_CACHED={}
APPS_SCANNED=0.0
APP_PICKER_LOCK=threading.Lock()
APP_PICKER_JOB=None
APP_PICKER_PROCESS=None
ICON_LOCK=threading.Lock()
ICON_CACHE={}
MACRO_LOCK=threading.Lock()
MACRO_CANCEL=threading.Event()
WIN=sys.platform=='win32'
FLAGS=subprocess.CREATE_NO_WINDOW if WIN else 0
DISCORD_DEFAULTS={'Microphone':'CTRL+ALT+SHIFT+F9','Deafen':'CTRL+ALT+SHIFT+F10','Screen sharing':'CTRL+ALT+SHIFT+F11','Disconnect':'CTRL+ALT+SHIFT+F12'}
OLD_DISCORD={'Microphone':'CTRL+SHIFT+M','Deafen':'CTRL+SHIFT+D','Screen sharing':'','Disconnect':''}
DEFAULT={'port':PORT,'auto_open':True,'apps':{},'discord':DISCORD_DEFAULTS.copy(),'discord_bindings_version':2,'discord_input':'scan','media_input':'auto'}
STATE={'cpu':None,'cpu_temp':None,'gpu':None,'gpu_temp':None,'ram_used':None,'ram_total':None,'ram_pct':None,'media':{},'audio':[],'performance':{},'macro':{'status':'idle'},'discord_voice':{'muted':None,'deafened':None,'revision':time.time_ns()//1000}}

def read_json(path,default):
    try: return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError): return default

def write_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2),encoding='utf-8')
    os.replace(tmp,path)

def load_config():
    with CONFIG_LOCK:
        DATA.mkdir(parents=True,exist_ok=True)
        if not CONFIG.exists(): shutil.copyfile(HERE/'config.example.json',CONFIG)
        raw=read_json(CONFIG,{})
        if not isinstance(raw,dict):raw={}
        if raw.get('discord_input')=='accessibility':
            raw['discord_input']='direct';write_json(CONFIG,raw)
        if raw.get('discord_bindings_version',0)<2:
            bindings=dict(raw.get('discord',{}))
            for name,old in OLD_DISCORD.items():
                if name not in bindings or str(bindings.get(name,'')).upper()==old:
                    bindings[name]=DISCORD_DEFAULTS[name]
            raw['discord']=bindings;raw['discord_bindings_version']=2
            write_json(CONFIG,raw)
        return {**DEFAULT,**raw}

def find_adb():
    candidates=[HERE/'platform-tools'/'adb.exe',HERE.parent/'platform-tools'/'adb.exe']
    if os.environ.get('ANDROID_HOME'): candidates.append(pathlib.Path(os.environ['ANDROID_HOME'])/'platform-tools'/'adb.exe')
    candidates.append(pathlib.Path(os.environ.get('LOCALAPPDATA',''))/'Android'/'Sdk'/'platform-tools'/'adb.exe')
    for p in candidates:
        if p.is_file(): return str(p)
    return shutil.which('adb')

def run(cmd,timeout=8):
    return subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',timeout=timeout,creationflags=FLAGS)

def devices(adb):
    p=run([adb,'devices','-l'])
    result={}
    for line in p.stdout.splitlines()[1:]:
        cols=line.split()
        if len(cols)>=2: result[cols[0]]=cols[1]
    return result

def paired():
    raw=read_json(PAIR,{})
    return raw if isinstance(raw,dict) and isinstance(raw.get('token'),str) and len(raw['token'])>=32 else {}

def launch_phone(adb,serial,pair,cfg,force=False):
    result=run([adb,'-s',serial,'reverse',f'tcp:{PORT}',f'tcp:{PORT}'])
    if result.returncode: raise RuntimeError(result.stderr.strip() or 'ADB reverse failed')
    if not (force or cfg.get('auto_open',True)): return
    installed=run([adb,'-s',serial,'shell','pm','path',PACKAGE])
    token=pair['token']
    if 'package:' in installed.stdout:
        p=run([adb,'-s',serial,'shell','am','start','-n',PACKAGE+'/.MainActivity','--es','deck_token',token])
    else:
        # Fragment keeps pairing secret outside HTTP request URLs; web UI immediately strips it.
        url=f'http://127.0.0.1:{PORT}/#token={token}'
        p=run([adb,'-s',serial,'shell','am','start','-a','android.intent.action.VIEW','-d',url])
    if p.returncode or 'Error:' in p.stdout: raise RuntimeError('Could not open phone deck; open the fixed address manually.')

def adb_watch(adb,pair):
    active=False; serial=pair.get('serial')
    while not STOP.is_set():
        if paired().get('token') != pair.get('token'): return
        try:
            online=devices(adb).get(serial)=='device'
            if online and not active:
                launch_phone(adb,serial,pair,load_config())
                print('Paired phone connected. USB tunnel ready.',flush=True);active=True
            elif not online and active:
                print('Phone disconnected; waiting for USB.',flush=True);active=False
        except Exception as e:
            if active: print('USB connection lost; retrying.',flush=True)
            active=False
        STOP.wait(2)

def get_gpu():
    if not WIN: return None,None
    exe=shutil.which('nvidia-smi')
    if not exe:
        q=pathlib.Path(os.environ.get('SystemRoot','C:\\Windows'))/'System32'/'nvidia-smi.exe'
        if q.is_file():exe=str(q)
    if exe:
        try:
            rv=run([exe,'--query-gpu=utilization.gpu,temperature.gpu','--format=csv,noheader,nounits'],4)
            vals=rv.stdout.splitlines()[0].split(',')
            a,b=map(float,vals[:2]);return (a if math.isfinite(a) else None),(b if math.isfinite(b) else None)
        except Exception:pass
    try:
        # Windows GPU Engine counters: maximum summed utilization for a hardware engine.
        command=r"$g=(Get-Counter '\GPU Engine(*)\Utilization Percentage' -ErrorAction Stop).CounterSamples; ($g|Group-Object { $_.InstanceName -replace '^pid_\d+_', '' }|ForEach-Object { ($_.Group|Measure-Object CookedValue -Sum).Sum }|Measure-Object -Maximum).Maximum"
        r=run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],7)
        return max(0,min(100,float(r.stdout.strip().replace(',','.')))),None
    except Exception:return None,None

def temperatures():
    # LibreHardwareMonitor is optional; avoids reporting a made-up CPU temperature.
    if not WIN: return None,None
    try:
        script=r"$s=Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor -ErrorAction Stop|Where-Object SensorType -eq 'Temperature'; $s|Select-Object Name,Identifier,Value|ConvertTo-Json -Compress"
        res=run(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],4)
        data=json.loads(res.stdout);data=data if isinstance(data,list) else [data]
        cpu=[float(x['Value']) for x in data if '/cpu/' in str(x.get('Identifier','')).lower() and x.get('Value') is not None and any(z in str(x.get('Name','')).lower() for z in ['package','core','tctl','tdie'])]
        gpu=[float(x['Value']) for x in data if '/gpu' in str(x.get('Identifier','')).lower() and x.get('Value') is not None]
        return max(cpu,default=None),max(gpu,default=None)
    except Exception:return None,None

def metrics_loop():
    psutil.cpu_percent(interval=None);previous=None
    while not STOP.is_set():
        vm=psutil.virtual_memory()
        details,previous=extras.performance(previous)
        with LOCK:
            STATE.update(cpu=round(psutil.cpu_percent(interval=None)),ram_used=round((vm.total-vm.available)/2**30,1),ram_total=round(vm.total/2**30,1),ram_pct=round(vm.percent))
            STATE['performance']={**STATE.get('performance',{}),**details}
        STOP.wait(1)

def slow_metrics_loop():
    while not STOP.is_set():
        gpu,gtemp=get_gpu();ctemp,alt_gpu=temperatures()
        with LOCK:STATE.update(gpu=gpu,gpu_temp=gtemp if gtemp is not None else alt_gpu,cpu_temp=ctemp)
        STOP.wait(4)

def extra_metrics_loop():
    # Slow optional sensor queries never hold up CPU, media or audio polling.
    while not STOP.is_set():
        exe=shutil.which('nvidia-smi')
        if not exe and WIN:
            candidate=pathlib.Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'nvidia-smi.exe'
            if candidate.is_file():exe=str(candidate)
        details=extras.gpu_details(run,exe,WIN)
        with LOCK:STATE['performance']={**STATE.get('performance',{}),**details}
        STOP.wait(15)

@contextmanager
def com_init():
    import comtypes
    comtypes.CoInitialize()
    try:yield
    finally:comtypes.CoUninitialize()

def endpoint():
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    dev=AudioUtilities.GetSpeakers()
    if hasattr(dev,'EndpointVolume'):return dev.EndpointVolume
    from comtypes import CLSCTX_ALL
    from ctypes import cast, POINTER
    return cast(dev.Activate(IAudioEndpointVolume._iid_,CLSCTX_ALL,None),POINTER(IAudioEndpointVolume))

def audio_list():
    if not WIN:return []
    from pycaw.pycaw import AudioUtilities
    out=[]
    with com_init():
        ep=endpoint();out.append({'id':'master','name':'System','volume':round(ep.GetMasterVolumeLevelScalar()*100),'muted':bool(ep.GetMute())})
        seen=set()
        for s in AudioUtilities.GetAllSessions():
            try:
                if s.Process is None:continue
                p=s.Process; name=p.name(); k=name.lower()
                if k in seen:continue
                seen.add(k);v=s.SimpleAudioVolume
                out.append({'id':k,'name':name.removesuffix('.exe'),'volume':round(v.GetMasterVolume()*100),'muted':bool(v.GetMute())})
            except Exception:continue
    return out

def set_audio(sid,value=None,mute=None):
    if not WIN:raise RuntimeError('Windows audio is required.')
    if not isinstance(sid,str) or len(sid)>180:raise ValueError('Invalid audio session')
    if value is not None and (not isinstance(value,(float,int)) or not 0<=value<=100):raise ValueError('Invalid volume')
    from pycaw.pycaw import AudioUtilities
    with com_init():
        if sid=='master':
            ep=endpoint()
            if value is not None:ep.SetMasterVolumeLevelScalar(value/100,None)
            if mute is not None:ep.SetMute(int(mute),None)
            return
        found=False
        for s in AudioUtilities.GetAllSessions():
            try:
                if s.Process is None or s.Process.name().lower()!=sid:continue
                v=s.SimpleAudioVolume
                if value is not None:v.SetMasterVolume(value/100,None)
                if mute is not None:v.SetMute(int(mute),None)
                found=True
            except Exception:continue
        if not found:raise RuntimeError('Audio app is not currently active.')

async def current_session():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager=await Manager.request_async()
    session=manager.get_current_session()
    if session is not None:return session
    sessions=manager.get_sessions()
    if sessions:
        for item in sessions:
            try:
                if int(item.get_playback_info().playback_status)==4:return item
            except Exception:pass
        for item in sessions:return item
    return None

async def media_info():
    session=await current_session()
    if session is None:return {'title':'Nothing playing','artist':'Start media on your PC','playing':False,'duration':0,'position':0,'seek':False}
    try:prop=await asyncio.wait_for(session.try_get_media_properties_async(),timeout=.9)
    except Exception:prop=None
    playback=session.get_playback_info()
    tl=session.get_timeline_properties()
    controls=playback.controls if playback else None
    playing=bool(playback and int(playback.playback_status)==4)
    duration=max(0,int(tl.end_time.total_seconds())) if tl else 0
    position=max(0,int(tl.position.total_seconds())) if tl else 0
    if tl and playing and duration:
        try:
            updated=tl.last_updated_time
            if updated.tzinfo is None:updated=updated.replace(tzinfo=datetime.timezone.utc)
            elapsed=max(0,(datetime.datetime.now(datetime.timezone.utc)-updated).total_seconds())
            rate=float(playback.playback_rate if playback.playback_rate is not None else 1)
            position=min(duration,max(0,int(position+elapsed*rate)))
        except Exception:pass
    return {'title':prop.title if prop and prop.title else 'Media', 'artist':prop.artist if prop and prop.artist else session.source_app_user_model_id, 'playing':playing,'duration':duration,'position':position,'seek':bool(controls and controls.is_playback_position_enabled)}

async def media_request(action,value=None):
    session=await current_session()
    if not session:raise RuntimeError('No active media session.')
    method={'play':'try_toggle_play_pause_async','prev':'try_skip_previous_async','next':'try_skip_next_async'}
    if action=='seek':
        if not isinstance(value,(float,int)) or not 0<=value<=86400:raise ValueError('Invalid seek position')
        ok=await session.try_change_playback_position_async(int(value*10_000_000))
    elif action=='play':
        # Chromium media sessions can expose explicit Play/Pause without a usable toggle.
        playback=session.get_playback_info()
        playing=bool(playback and int(playback.playback_status)==4)
        direct='try_pause_async' if playing else 'try_play_async'
        try:ok=await getattr(session,direct)()
        except Exception:ok=False
        if not ok:ok=await session.try_toggle_play_pause_async()
    else:ok=await getattr(session,method[action])()
    if not ok:raise RuntimeError('Media player did not accept this command.')

def playback_state(session):
    try:
        status=int(session.get_playback_info().playback_status)
        if status==4:return True
        if status in (3,5):return False
    except Exception:pass
    return None

async def wait_playback(session,desired,seconds=.9):
    end=time.monotonic()+seconds
    while True:
        if playback_state(session) is desired:return True
        if time.monotonic()>=end:return False
        await asyncio.sleep(.12)

async def verified_media_toggle():
    session=await current_session()
    if session is None:return None
    before=playback_state(session)
    if before is None:return None
    desired=not before
    source=str(getattr(session,'source_app_user_model_id','') or '')
    method='try_play_async' if desired else 'try_pause_async'
    try:accepted=await asyncio.wait_for(getattr(session,method)(),timeout=.7)
    except Exception:accepted=False
    if await wait_playback(session,desired,.85):return {'confirmed':True,'desired':desired,'source':source}
    # Only use a discrete, idempotent fallback; don't send a second toggle on stale state.
    if WIN and source:
        try:
            media_app_command('resume' if desired else 'pause',source)
            if await wait_playback(session,desired,.85):return {'confirmed':True,'desired':desired,'source':source,'fallback':True}
        except Exception:pass
    return {'confirmed':False,'desired':desired,'source':source,'accepted':bool(accepted)}

def close_media_bridge():
    global MEDIA_BRIDGE,MEDIA_BRIDGE_LINES
    proc=MEDIA_BRIDGE
    MEDIA_BRIDGE=None;MEDIA_BRIDGE_LINES=None
    if proc:
        try:proc.terminate();proc.wait(timeout=1)
        except Exception:
            try:proc.kill()
            except Exception:pass

def powershell_media(action,value=None):
    # Persistent process, so a status refresh doesn't spawn PowerShell every second.
    global MEDIA_BRIDGE,MEDIA_BRIDGE_LINES,MEDIA_BRIDGE_COOLDOWN
    if not WIN:raise RuntimeError('Windows media is required.')
    with MEDIA_BRIDGE_LOCK:
        if time.monotonic()<MEDIA_BRIDGE_COOLDOWN:raise RuntimeError('Windows media bridge temporarily unavailable')
        try:
            if MEDIA_BRIDGE is None or MEDIA_BRIDGE.poll() is not None:
                close_media_bridge()
                script=(HERE/'media_bridge.ps1').read_text(encoding='utf-8')
                proc=subprocess.Popen(['powershell.exe','-NoLogo','-NoProfile','-NonInteractive','-Command',script],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace',bufsize=1,creationflags=FLAGS)
                lines=queue.Queue()
                def reader():
                    try:
                        for line in proc.stdout:lines.put(line)
                    finally:lines.put(None)
                threading.Thread(target=reader,daemon=True).start()
                MEDIA_BRIDGE=proc;MEDIA_BRIDGE_LINES=lines
                line=lines.get(timeout=3)
                if line is None:raise RuntimeError('Windows media bridge stopped')
                ready=json.loads(line)
                if not ready.get('ready'):raise RuntimeError(ready.get('error','Windows media bridge failed'))
            MEDIA_BRIDGE.stdin.write(json.dumps({'action':action,'position':value})+'\n');MEDIA_BRIDGE.stdin.flush()
            line=MEDIA_BRIDGE_LINES.get(timeout=2.6)
            if line is None:raise RuntimeError('Windows media bridge stopped')
            result=json.loads(line)
        except Exception:
            close_media_bridge();MEDIA_BRIDGE_COOLDOWN=time.monotonic()+20;raise
        if not result.get('ok'):raise RuntimeError(result.get('error','Media command failed'))
        return result

def media_app_command(action,source=None):
    if not WIN:raise RuntimeError('Windows media controls are required.')
    from ctypes import wintypes
    user32=ctypes.WinDLL('user32',use_last_error=True)
    user32.GetForegroundWindow.restype=wintypes.HWND
    user32.GetShellWindow.restype=wintypes.HWND
    user32.SendMessageTimeoutW.argtypes=[wintypes.HWND,wintypes.UINT,ctypes.c_size_t,ctypes.c_ssize_t,wintypes.UINT,wintypes.UINT,ctypes.POINTER(ctypes.c_size_t)]
    user32.SendMessageTimeoutW.restype=ctypes.c_ssize_t
    target=user32.GetForegroundWindow() or user32.GetShellWindow()
    if source:
        source=source.casefold()
        allowed={'brave':'brave.exe','chrome':'chrome.exe','msedge':'msedge.exe','firefox':'firefox.exe','spotify':'spotify.exe','opera':'opera.exe','vivaldi':'vivaldi.exe'}
        exe=next((exe for name,exe in allowed.items() if name in source),None)
        if not exe:raise RuntimeError('No supported application window matched the media session')
        candidates=[]
        enum_cb=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
        user32.IsWindowVisible.argtypes=[wintypes.HWND]
        user32.GetWindowTextLengthW.argtypes=[wintypes.HWND]
        @enum_cb
        def collect(hwnd,lparam):
            try:
                pid=wintypes.DWORD();user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
                if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd)>0 and psutil.Process(pid.value).name().casefold()==exe:candidates.append(hwnd)
            except Exception:pass
            return True
        user32.EnumWindows.argtypes=[enum_cb,wintypes.LPARAM];user32.EnumWindows(collect,0)
        if not candidates:raise RuntimeError('The active media application window could not be located')
        if target not in candidates:target=candidates[0]
    if not target:raise RuntimeError('No Windows desktop window found')
    result=ctypes.c_size_t()
    cmd={'play':14,'next':11,'prev':12,'resume':46,'pause':47}[action]
    ok=user32.SendMessageTimeoutW(target,0x0319,target,cmd<<16,0x0002,450,ctypes.byref(result))
    if not ok:raise RuntimeError('Windows app command was not delivered')
    return 'app_command'


def media_action(action,value=None,mode='auto'):
    keys={'play':'MEDIA_PLAY_PAUSE','prev':'MEDIA_PREV','next':'MEDIA_NEXT'}
    if action=='seek' and (not isinstance(value,(float,int)) or not 0<=value<=86400):raise ValueError('Invalid seek position')
    if mode=='auto' and action=='play' and WIN:
        try:verified=asyncio.run(asyncio.wait_for(verified_media_toggle(),timeout=3.5))
        except Exception:verified=None
        if verified is not None:
            if verified['confirmed']:
                with LOCK:
                    STATE['media']={**STATE['media'],'playing':verified['desired']}
                return 'app_command_confirmed' if verified.get('fallback') else 'session_confirmed'
            raise RuntimeError('Windows did not confirm Play/Pause. Use Media control → Legacy media keys or Windows app command to test the OS route.')
    if mode=='auto' or action=='seek':
        try:
            asyncio.run(asyncio.wait_for(media_request(action,value),timeout=1.65))
            return 'session'
        except Exception:
            if WIN:
                try:powershell_media(action,value);return 'windows_session'
                except Exception:pass
            if action not in keys:raise RuntimeError('This player does not support seeking.')
    if mode=='app_command':return media_app_command(action)
    if mode=='legacy':
        hotkey(keys[action],mode='legacy');return 'legacy_media_key'
    if action not in keys:raise ValueError('Unsupported media action')
    if mode=='auto':
        hotkey(keys[action]);return 'media_key'
    hotkey(keys[action],mode='scan');return 'media_key'

def audio_loop():
    while not STOP.is_set():
        try:
            with AUDIO_LOCK:
                a=audio_list()
                with LOCK:STATE['audio']=a
        except Exception:
            with LOCK:STATE['audio']=[]
        STOP.wait(.9)

def media_loop():
    while not STOP.is_set():
        try:
            m=asyncio.run(asyncio.wait_for(media_info(),timeout=2))
            m['backend']='PyWinRT'
        except Exception as exc:
            try:
                m=powershell_media('state')['media'];m['backend']='Windows PowerShell'
            except Exception as fallback:
                m={'title':'Media controls','artist':'Metadata unavailable • try another input method','playing':None,'duration':0,'position':0,'seek':False,'backend':'Windows media keys','error':type(exc).__name__}
        with LOCK:STATE['media']=m
        STOP.wait(1.2)

def apply_audio_change(sid,value,mute):
    with AUDIO_LOCK:
        set_audio(sid,value,mute)
        # Reflect the actual applied value to polling clients immediately rather than waiting for the next scan.
        with LOCK:
            updated=[]
            for item in STATE['audio']:
                row=dict(item)
                if row['id']==sid:
                    if value is not None:row['volume']=round(value)
                    if mute is not None:row['muted']=bool(mute)
                updated.append(row)
            STATE['audio']=updated

VK={'CTRL':0x11,'SHIFT':0x10,'ALT':0x12,'WIN':0x5B,'ENTER':0x0D,'ESC':0x1B,'SPACE':0x20,'TAB':0x09,'BACKSPACE':0x08,'DELETE':0x2E,'INSERT':0x2D,'HOME':0x24,'END':0x23,'PAGEUP':0x21,'PAGEDOWN':0x22,'UP':0x26,'DOWN':0x28,'LEFT':0x25,'RIGHT':0x27,'PRINTSCREEN':0x2C,'MEDIA_PLAY_PAUSE':0xB3,'MEDIA_PREV':0xB1,'MEDIA_NEXT':0xB0,'VOLUME_MUTE':0xAD,'VOLUME_DOWN':0xAE,'VOLUME_UP':0xAF}
VK.update({chr(c):c for c in range(65,91)});VK.update({str(n):0x30+n for n in range(10)});VK.update({f'F{n}':0x6F+n for n in range(1,25)})
def parse_hotkey(combo):
    if not isinstance(combo,str) or len(combo)>80:raise ValueError('Invalid key combination')
    keys=[s.strip().upper() for s in combo.split('+')]
    if not 1<=len(keys)<=5 or any(k not in VK for k in keys) or len(set(keys))!=len(keys):raise ValueError('Unknown key; use e.g. CTRL+SHIFT+S, F9 or WIN+SHIFT+S.')
    return [VK[k] for k in keys]
def key_specs(combo,mode,mapper):
    # Map generic modifiers to their left-hand physical key codes.
    modifiers={0x11:0xA2,0x10:0xA0,0x12:0xA4}
    keys=[modifiers.get(k,k) for k in parse_hotkey(combo)]
    keys.sort(key=lambda vk:0 if vk in (0xA2,0xA0,0xA4,0x5B) else 1)
    extended={0x5B,0x21,0x22,0x23,0x24,0x25,0x26,0x27,0x28,0x2D,0x2E,0xAD,0xAE,0xAF,0xB0,0xB1,0xB3}
    fallback={0xB3:0xE022,0xB0:0xE019,0xB1:0xE010,0xAD:0xE020,0xAE:0xE02E,0xAF:0xE030}
    out=[]
    for vk in keys:
        full=mapper(vk) or fallback.get(vk,0)
        scan=full & 0xff
        flags=1 if (full & 0xff00)==0xe000 or vk in extended else 0
        physical=mode=='scan' and scan!=0
        out.append((0 if physical else vk,scan,flags|(8 if physical else 0),vk))
    return out

def hotkey(combo,mode='scan',hold=.13):
    parse_hotkey(combo)
    if not WIN:raise RuntimeError('Windows input is required.')
    if mode not in ('scan','virtual','legacy'):raise ValueError('Invalid input mode')
    from ctypes import wintypes
    class KEYBDINPUT(ctypes.Structure):
        _fields_=[('wVk',wintypes.WORD),('wScan',wintypes.WORD),('dwFlags',wintypes.DWORD),('time',wintypes.DWORD),('dwExtraInfo',ctypes.c_size_t)]
    class MOUSEINPUT(ctypes.Structure):
        _fields_=[('dx',wintypes.LONG),('dy',wintypes.LONG),('mouseData',wintypes.DWORD),('dwFlags',wintypes.DWORD),('time',wintypes.DWORD),('dwExtraInfo',ctypes.c_size_t)]
    class HARDWAREINPUT(ctypes.Structure):
        _fields_=[('uMsg',wintypes.DWORD),('wParamL',wintypes.WORD),('wParamH',wintypes.WORD)]
    class INPUTUNION(ctypes.Union):
        _fields_=[('ki',KEYBDINPUT),('mi',MOUSEINPUT),('hi',HARDWAREINPUT)]
    class INPUT(ctypes.Structure):
        _anonymous_=('u',)
        _fields_=[('type',wintypes.DWORD),('u',INPUTUNION)]
    user32=ctypes.WinDLL('user32',use_last_error=True)
    user32.MapVirtualKeyW.argtypes=[wintypes.UINT,wintypes.UINT]
    user32.MapVirtualKeyW.restype=wintypes.UINT
    user32.SendInput.argtypes=[wintypes.UINT,ctypes.POINTER(INPUT),ctypes.c_int]
    user32.SendInput.restype=wintypes.UINT
    user32.keybd_event.argtypes=[wintypes.BYTE,wintypes.BYTE,wintypes.DWORD,ctypes.c_size_t]
    user32.keybd_event.restype=None
    specs=key_specs(combo,mode,lambda vk:user32.MapVirtualKeyW(vk,4))
    def send(spec,up=False):
        vk,scan,flags,original=spec
        if mode=='legacy':
            user32.keybd_event(original,scan,(flags&1)|(2 if up else 0),0);return
        event=INPUT(type=1,ki=KEYBDINPUT(vk,scan,flags|(2 if up else 0),0,0))
        if user32.SendInput(1,ctypes.byref(event),ctypes.sizeof(INPUT))!=1:
            raise RuntimeError('Windows rejected input. Run Discord and Deck at the same privilege level.')
    with INPUT_LOCK:
        sent=[]
        try:
            for spec in specs:send(spec);sent.append(spec);time.sleep(.025)
            time.sleep(hold)
        finally:
            for spec in reversed(sent):
                try:send(spec,True);time.sleep(.012)
                except Exception:pass

def publish_discord_voice(raw=None):
    raw=raw if isinstance(raw,dict) else {}
    with LOCK:
        voice={k:raw.get(k) if type(raw.get(k)) is bool else None for k in ('muted','deafened')}
        voice['revision']=max(STATE['discord_voice']['revision']+1,time.time_ns()//1000)
        STATE['discord_voice']=voice
        return dict(voice)

def close_discord_bridge():
    global DISCORD_BRIDGE,DISCORD_BRIDGE_LINES
    proc=DISCORD_BRIDGE
    DISCORD_BRIDGE=None;DISCORD_BRIDGE_LINES=None
    if proc is not None:
        try:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=.4)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=.4)
        except (OSError,subprocess.SubprocessError):pass
        try:proc.stdin.close()
        except (OSError,AttributeError):pass

def discord_worker(action,timeout=7.0):
    global DISCORD_BRIDGE,DISCORD_BRIDGE_LINES
    if not WIN:raise RuntimeError('Windows Discord controls are required.')
    if action not in (*DISCORD_DEFAULTS,'state','diagnose'):raise ValueError('Invalid Discord action')
    deadline=time.monotonic()+timeout
    if not DISCORD_BRIDGE_LOCK.acquire(timeout=timeout):
        raise subprocess.TimeoutExpired('Discord accessibility',timeout)
    try:
        if DISCORD_BRIDGE is None or DISCORD_BRIDGE.poll() is not None:
            close_discord_bridge()
            proc=subprocess.Popen([sys.executable,str(HERE/'discord_controls.py'),'serve'],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                text=True,encoding='utf-8',errors='replace',bufsize=1,creationflags=FLAGS)
            lines=queue.Queue()
            def reader():
                try:
                    for line in proc.stdout:lines.put(line)
                finally:
                    lines.put(None)
                    proc.stdout.close()
            DISCORD_BRIDGE=proc;DISCORD_BRIDGE_LINES=lines
            threading.Thread(target=reader,daemon=True).start()
        DISCORD_BRIDGE.stdin.write(json.dumps({'action':action})+'\n');DISCORD_BRIDGE.stdin.flush()
        try:line=DISCORD_BRIDGE_LINES.get(timeout=max(0,deadline-time.monotonic()))
        except queue.Empty:raise subprocess.TimeoutExpired('Discord accessibility',timeout) from None
        if line is None:raise OSError('Accessibility worker stopped')
        status=json.loads(line)
        if not isinstance(status,dict):raise ValueError('Invalid accessibility response')
    except subprocess.TimeoutExpired:
        close_discord_bridge();publish_discord_voice();raise
    except (OSError,ValueError,subprocess.SubprocessError):
        close_discord_bridge();publish_discord_voice()
        raise RuntimeError('Discord accessibility worker returned no result. Run DiagnoseDiscord.bat.') from None
    else:
        if not status.get('ok'):
            publish_discord_voice(status.get('voice_state'))
            raise RuntimeError(str(status.get('error','Discord direct control failed'))[:180])
        status['discord_voice']=publish_discord_voice(status.get('voice_state'))
        return status
    finally:DISCORD_BRIDGE_LOCK.release()

def discord_state_loop():
    global DISCORD_DIRECT_COOLDOWN
    while not STOP.is_set():
        try:
            if WIN and load_config().get('discord_input')=='direct':
                if time.monotonic()>=DISCORD_DIRECT_COOLDOWN:
                    try:discord_worker('state')
                    except subprocess.TimeoutExpired:DISCORD_DIRECT_COOLDOWN=time.monotonic()+10
            else:
                with DISCORD_BRIDGE_LOCK:
                    if DISCORD_BRIDGE is not None:close_discord_bridge()
                    with LOCK:
                        known=any(STATE['discord_voice'][k] is not None for k in ('muted','deafened'))
                    if known:publish_discord_voice()
        except Exception:pass
        STOP.wait(.7)

def discord_direct(action):
    global DISCORD_DIRECT_COOLDOWN
    if action not in DISCORD_DEFAULTS:raise ValueError('Invalid Discord action')
    if time.monotonic()<DISCORD_DIRECT_COOLDOWN:raise RuntimeError('Discord accessibility timed out recently. Wait 10 seconds.')
    try:
        return discord_worker(action)
    except subprocess.TimeoutExpired:
        DISCORD_DIRECT_COOLDOWN=time.monotonic()+10
        raise RuntimeError('Discord accessibility did not respond in 7 seconds. No retry or focus switch was made. Run DiagnoseDiscord.bat.') from None

def start_menu_roots():
    roots=[]
    for env in ('APPDATA','PROGRAMDATA'):
        base=os.environ.get(env)
        if base:
            roots.append(pathlib.Path(base)/'Microsoft'/'Windows'/'Start Menu'/'Programs')
    return roots

def discover_installed_apps(roots=None):
    found={}
    for root in start_menu_roots() if roots is None else roots:
        try:
            for link in root.rglob('*.lnk'):
                try:
                    if not link.is_file():continue
                    path=link.resolve()
                    if not path.is_relative_to(root.resolve()):continue
                    name=link.stem.strip()
                    if not name or len(name)>120:continue
                    if any(term in name.casefold() for term in ('uninstall','readme','release notes')):continue
                    key='start_'+hashlib.sha256(str(path).casefold().encode('utf-8')).hexdigest()[:24]
                    found[key]={'name':name,'shortcut':str(path),'source':'Start menu'}
                    if len(found)>=800:break
                except (OSError,ValueError):continue
        except OSError:continue
    if WIN:
        for env in ('ProgramFiles(x86)','ProgramFiles'):
            base=os.environ.get(env)
            if not base:continue
            exe=pathlib.Path(base)/'Epic Games'/'Launcher'/'Portal'/'Binaries'/'Win64'/'EpicGamesLauncher.exe'
            if exe.is_file():
                found['installed_epic']={'name':'Epic Games Launcher','path':str(exe),'source':'Installed app'}
                break
    return found

def app_catalog(cfg,refresh=False):
    global APPS_CACHED,APPS_SCANNED
    if WIN:
        with APPS_LOCK:
            if refresh or not APPS_SCANNED or time.monotonic()-APPS_SCANNED>45:
                APPS_CACHED=discover_installed_apps();APPS_SCANNED=time.monotonic()
            found=dict(APPS_CACHED)
    else:found={}
    found.update({k:{**v,'source':v.get('source','Configured')} for k,v in cfg.get('apps',{}).items() if isinstance(v,dict)})
    return found

def public_apps(cfg,refresh=False):
    return sorted([{'id':k,'name':v.get('name',k),'source':v.get('source','Configured')} for k,v in app_catalog(cfg,refresh).items()],key=lambda x:x['name'].casefold())

def local_executable(raw):
    """Only an existing absolute .exe selected locally. Never a shell command."""
    if not isinstance(raw,str) or not raw or '\0' in raw or len(raw)>32767:
        raise ValueError('Choose an existing Windows executable (.exe).')
    path=pathlib.Path(raw)
    if not path.is_absolute() or path.suffix.casefold()!='.exe' or (WIN and str(path).startswith('\\\\')):
        raise ValueError('Choose a local Windows executable (.exe).')
    try:path=path.resolve(strict=True)
    except (OSError,RuntimeError,ValueError):raise ValueError('The selected executable is no longer available.') from None
    try:is_file=path.is_file()
    except OSError:raise ValueError('The selected executable is not accessible.') from None
    if not is_file or path.suffix.casefold()!='.exe' or (WIN and str(path).startswith('\\\\')):
        raise ValueError('Choose a local Windows executable (.exe).')
    return path

def register_local_app(raw):
    path=local_executable(raw)
    ident='custom_'+hashlib.sha256(os.path.normcase(str(path)).encode('utf-8')).hexdigest()[:24]
    name=path.stem.strip()[:120] or 'Custom app'
    with CONFIG_LOCK:
        cfg=load_config()
        if not isinstance(cfg.get('apps'),dict):raise RuntimeError('Invalid PC app configuration. Check EditPCConfig.bat.')
        apps=dict(cfg['apps'])
        previous=apps.get(ident)
        if previous is not None and (not isinstance(previous,dict) or previous.get('source')!='Custom location'):
            raise RuntimeError('Custom app ID conflicts with an existing configured app.')
        if isinstance(previous,dict):name=str(previous.get('name') or name)[:120]
        apps[ident]={'name':name,'path':str(path),'source':'Custom location'}
        cfg['apps']=apps;write_json(CONFIG,cfg)
    return {'id':ident,'name':name,'source':'Custom location'}

def custom_app_status(job):
    if not isinstance(job,str) or len(job)>80:raise ValueError('Invalid app picker request.')
    with APP_PICKER_LOCK:
        current=APP_PICKER_JOB
        if not current or current['job']!=job:raise ValueError('The PC app picker is no longer active. Open it again.')
        return dict(current)

def cancel_custom_app(job=None):
    global APP_PICKER_PROCESS
    with APP_PICKER_LOCK:
        if not APP_PICKER_JOB or (job is not None and APP_PICKER_JOB['job']!=job):
            if job is None:return
            raise ValueError('The PC app picker is no longer active.')
        if APP_PICKER_JOB['status']=='pending':
            APP_PICKER_JOB['status']='cancelled'
            proc=APP_PICKER_PROCESS;APP_PICKER_PROCESS=None
            if proc is not None:
                try:proc.terminate()
                except OSError:pass
        return dict(APP_PICKER_JOB)

def begin_custom_app():
    global APP_PICKER_JOB,APP_PICKER_PROCESS
    if not WIN:raise RuntimeError('The app picker requires Windows.')
    pair_token=paired().get('token')
    if not pair_token:raise RuntimeError('Pair a phone before adding an application.')
    with APP_PICKER_LOCK:
        if APP_PICKER_JOB and APP_PICKER_JOB['status']=='pending':
            return dict(APP_PICKER_JOB)
        ident=secrets.token_urlsafe(18)
        # A fixed, local helper. No arguments, paths or shell commands from HTTP.
        try:
            proc=subprocess.Popen([sys.executable,str(HERE/'app_picker.py')],
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,
                text=True,encoding='utf-8',errors='replace',creationflags=FLAGS)
        except OSError:raise RuntimeError('Could not open the PC app picker.') from None
        APP_PICKER_PROCESS=proc
        APP_PICKER_JOB={'job':ident,'status':'pending'}
        def worker():
            global APP_PICKER_PROCESS
            result={'status':'failed','error':'Could not open the PC file picker. Use EditPCConfig.bat if needed.'}
            raw=None
            try:
                out,_=proc.communicate(timeout=120)
                if proc.returncode==0:
                    data=json.loads(out.strip())
                    raw=data.get('path')
                    if raw is None:result={'status':'cancelled'}
                    else:result={'status':'selected'}
            except subprocess.TimeoutExpired:
                try:proc.kill();proc.communicate(timeout=3)
                except (OSError,subprocess.SubprocessError):pass
                result={'status':'failed','error':'PC file picker timed out. Open it again.'}
            except (OSError,ValueError,AttributeError,subprocess.SubprocessError):pass
            with APP_PICKER_LOCK:
                if not APP_PICKER_JOB or APP_PICKER_JOB['job']!=ident or APP_PICKER_JOB['status']!='pending':return
                APP_PICKER_PROCESS=None
                if result['status']=='selected':
                    # Re-check pairing before writing. The local user selected the
                    # file; registration does not launch the executable.
                    if paired().get('token')!=pair_token:result={'status':'cancelled'}
                    else:
                        try:result={'status':'added','app':register_local_app(raw)}
                        except ValueError as exc:result={'status':'failed','error':str(exc)}
                        except (OSError,RuntimeError,TypeError):result={'status':'failed','error':'Could not save the custom app to PC configuration.'}
                APP_PICKER_JOB.update(result)
        try:threading.Thread(target=worker,daemon=True).start()
        except Exception:
            APP_PICKER_JOB={'job':ident,'status':'failed','error':'Could not start the PC app picker.'}
            APP_PICKER_PROCESS=None
            try:proc.terminate()
            except OSError:pass
            raise RuntimeError('Could not start the PC app picker.') from None
        return dict(APP_PICKER_JOB)

def launch_app(name,cfg):
    if not WIN:raise RuntimeError('Windows app launching is required.')
    if not isinstance(name,str) or len(name)>200:raise ValueError('Invalid app selection')
    apps=app_catalog(cfg)
    if name not in apps:raise ValueError('App is not in the current PC catalog. Refresh installed apps or configure its path on Windows.')
    app=apps[name]
    if app.get('source')=='Custom location':
        path=local_executable(app.get('path'))
        try:subprocess.Popen([str(path)],cwd=str(path.parent),shell=False,creationflags=0)
        except OSError:raise RuntimeError('The custom application could not be started. Verify the executable on your PC.') from None
        return
    if app.get('shortcut'):
        shortcut=pathlib.Path(app['shortcut'])
        if not shortcut.is_file():raise RuntimeError('The Start Menu shortcut is no longer installed.')
        os.startfile(str(shortcut));return
    if app.get('uri'):
        uri=app['uri']
        # All URLs originate in local PC configuration, never from the phone.
        if not uri.startswith(('https://','http://','steam://')):raise ValueError('Unsupported app URI')
        os.startfile(uri);return
    path=os.path.expandvars(str(app.get('path','')))
    if not path:raise ValueError('No executable configured')
    # Useful version-independent discovery of Blender and VS Code.
    if name=='blender' and not pathlib.Path(path).is_file():
        found=sorted(pathlib.Path(os.environ.get('ProgramFiles','C:\\Program Files')).glob('Blender Foundation/Blender*/blender.exe'),reverse=True)
        if found:path=str(found[0])
    if name=='vscode' and not pathlib.Path(path).is_file():
        p=pathlib.Path(os.environ.get('ProgramFiles','C:\\Program Files'))/'Microsoft VS Code'/'Code.exe'
        if p.is_file():path=str(p)
    if not pathlib.Path(path).is_file() and not shutil.which(path):raise ValueError('Executable not found; edit your Windows app configuration.')
    subprocess.Popen([path],shell=False,creationflags=0)


def macro_start(steps,cfg):
    steps=extras.validate_steps(steps,parse_hotkey,app_catalog(cfg))
    # Validate the complete sequence before executing any step.
    if not MACRO_LOCK.acquire(blocking=False):raise RuntimeError('A macro is already running.')
    MACRO_CANCEL.clear();job=secrets.token_hex(8)
    with LOCK:STATE['macro']={'id':job,'status':'running','step':0,'total':len(steps)}
    def worker():
        try:
            for index,step in enumerate(steps,1):
                if STOP.is_set() or MACRO_CANCEL.is_set():break
                with LOCK:STATE['macro']={'id':job,'status':'running','step':index,'total':len(steps)}
                if step['type']=='wait':MACRO_CANCEL.wait(step['ms']/1000)
                else:handle_action(step,cfg)
            status='cancelled' if STOP.is_set() or MACRO_CANCEL.is_set() else 'done'
            with LOCK:STATE['macro']={'id':job,'status':status,'step':index,'total':len(steps)}
        except Exception:
            with LOCK:STATE['macro']={'id':job,'status':'failed','step':index,'total':len(steps),'error':'A step failed. Remaining steps were not run.'}
        finally:MACRO_LOCK.release()
    try:threading.Thread(target=worker,daemon=True).start()
    except Exception:MACRO_LOCK.release();raise
    return {'ok':True,'job':job}

def icon_batch(ids,cfg):
    if not isinstance(ids,list) or len(ids)>24 or not all(isinstance(i,str) and len(i)<=200 for i in ids):raise ValueError('Invalid app icon request')
    if not ICON_LOCK.acquire(blocking=False):return {}
    try:
        catalog=app_catalog(cfg)
        paths=extras.icon_paths(catalog,ids)
        missing={i:p for i,p in paths.items() if (i,p) not in ICON_CACHE}
        if missing:
            found=extras.extract_icons(missing,HERE/'app_icons.ps1',FLAGS)
            if len(ICON_CACHE)>800:ICON_CACHE.clear()
            for i,p in missing.items():
                if i in found:ICON_CACHE[(i,p)]=found[i]
        return {i:ICON_CACHE[(i,p)] for i,p in paths.items() if ICON_CACHE.get((i,p))}
    finally:ICON_LOCK.release()

def backup_folder():
    folder=DATA/'backups';folder.mkdir(parents=True,exist_ok=True);return folder

def backup_pc(cfg):
    # Only explicit preferences and Discord shortcut strings, never paths/tokens.
    return {k:cfg.get(k,DEFAULT[k]) for k in ('auto_open','discord','discord_input','media_input')}

def validate_backup_pc(pc):
    if not isinstance(pc,dict):raise ValueError('Invalid PC preferences')
    out={}
    if type(pc.get('auto_open')) is bool:out['auto_open']=pc['auto_open']
    if pc.get('discord_input') in ('scan','virtual','legacy','direct'):out['discord_input']=pc['discord_input']
    if pc.get('media_input') in ('auto','scan','legacy','app_command'):out['media_input']=pc['media_input']
    if isinstance(pc.get('discord'),dict):
        bindings={}
        for k in DISCORD_DEFAULTS:
            v=pc['discord'].get(k,'')
            if not isinstance(v,str):raise ValueError('Invalid Discord shortcut')
            if v:parse_hotkey(v)
            bindings[k]=v
        out['discord']=bindings;out['discord_bindings_version']=2
    return out

def backup_save(raw,cfg):
    layout=extras.validate_layout(raw,parse_hotkey)
    assets={}
    for profile in layout['profiles']:
        for tile in profile['apps']+profile['custom']:
            i=tile.get('customIcon')
            if i and i not in assets:
                try:assets[i]=base64.b64encode(extras.custom_icon(DATA,i)).decode()
                except (OSError,ValueError):continue
    stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    ident='deck-'+stamp+'-'+secrets.token_hex(3)
    document={'format':'dekvoro-backup','layout':layout,'pc':validate_backup_pc(backup_pc(cfg)),'icons':assets}
    if len(json.dumps(document,indent=2).encode())>extras.MAX_BACKUP:raise ValueError('Backup is too large. Reduce custom icon sizes.')
    write_json(backup_folder()/(ident+'.json'),document)
    return {'ok':True,'id':ident}

def backup_read(ident,cfg):
    if not isinstance(ident,str) or not extras.BACKUP_RE.fullmatch(ident):raise ValueError('Invalid backup ID')
    p=backup_folder()/(ident+'.json')
    if not p.is_file() or p.stat().st_size>extras.MAX_BACKUP:raise ValueError('Backup missing or too large')
    doc=read_json(p,{})
    if not isinstance(doc,dict) or doc.get('format') not in ('dekvoro-backup','ystreem-deck-backup'):raise ValueError('Invalid backup format')
    layout=extras.validate_layout(doc.get('layout'),parse_hotkey)
    prefs=validate_backup_pc(doc.get('pc',{}))
    assets=doc.get('icons',{})
    if not isinstance(assets,dict) or len(assets)>150:raise ValueError('Invalid backup icon list')
    verified=[]
    for i,v in assets.items():
        data=extras.decode_png(v)
        if hashlib.sha256(data).hexdigest()[:24]!=i:raise ValueError('Invalid backup icon checksum')
        verified.append(data)
    for data in verified:extras.store_icon(DATA,data)
    with CONFIG_LOCK:
        current=load_config();current.update(prefs);write_json(CONFIG,current)
    return {'ok':True,'layout':layout}

def extra_action(body,cfg):
    kind=body.get('type')
    if kind=='macro_start':return macro_start(body.get('steps'),cfg)
    if kind=='macro_cancel':MACRO_CANCEL.set();return {'ok':True}
    if kind=='app_icons':return {'ok':True,'icons':icon_batch(body.get('ids'),cfg)}
    if kind=='custom_icons':return {'ok':True,'icons':extras.installed_icon_files(DATA)}
    if kind=='custom_icon_read':
        ids=body.get('ids')
        if not isinstance(ids,list) or len(ids)>12:raise ValueError('Invalid icon request')
        images={}
        for i in ids:
            try:images[i]=base64.b64encode(extras.custom_icon(DATA,i)).decode()
            except (ValueError,OSError,TypeError):continue
        return {'ok':True,'icons':images}
    if kind=='custom_icon_upload':
        return {'ok':True,'id':extras.store_icon(DATA,extras.decode_png(body.get('png')))}
    if kind=='backup_save':return backup_save(body.get('layout'),cfg)
    if kind=='backup_list':
        return {'ok':True,'backups':[p.stem for p in sorted(backup_folder().glob('deck-*.json'),reverse=True) if extras.BACKUP_RE.fullmatch(p.stem)][:100]}
    if kind=='backup_restore':return backup_read(body.get('id'),cfg)
    if kind=='open_local_folder':
        name=body.get('name')
        if name not in ('backups','icons'):raise ValueError('Invalid folder')
        if not WIN:raise RuntimeError('Windows is required.')
        folder=DATA/name;folder.mkdir(parents=True,exist_ok=True);os.startfile(str(folder));return {'ok':True}
    raise ValueError('Unsupported action')

def handle_action(body,cfg):
    if not isinstance(body,dict):raise ValueError('Invalid action')
    kind=body.get('type')
    if kind=='app':launch_app(body.get('id'),cfg)
    elif kind=='hotkey':hotkey(body.get('keys'))
    elif kind=='refresh_apps':return {'ok':True,'apps':public_apps(cfg,refresh=True)}
    elif kind=='custom_app_begin':
        if set(body)!={'type'}:raise ValueError('Select the executable on the PC, not through the phone API.')
        return begin_custom_app()
    elif kind=='custom_app_status':
        if set(body)!={'type','job'}:raise ValueError('Invalid app picker request.')
        return custom_app_status(body['job'])
    elif kind=='custom_app_cancel':
        if set(body)!={'type','job'} or not isinstance(body['job'],str):raise ValueError('Invalid app picker request.')
        return cancel_custom_app(body['job'])
    elif kind=='discord':
        key=body.get('id');combo=cfg.get('discord',{}).get(key)
        mode=cfg.get('discord_input','scan')
        if not DISCORD_LOCK.acquire(blocking=False):raise RuntimeError('A Discord command is already running. Wait a moment.')
        try:
            if mode=='direct':
                result=discord_direct(key)
                return {'ok':True,'input_method':mode,'discord_voice':result['discord_voice']}
            else:
                if not combo:raise ValueError('Configure this Discord keybind on the PC first.')
                hotkey(combo,mode=mode,hold=.20)
        finally:DISCORD_LOCK.release()
        return {'ok':True,'input_method':mode}
    elif kind=='discord_diagnose':
        if not DISCORD_LOCK.acquire(blocking=False):raise RuntimeError('A Discord command is already running. Wait a moment.')
        try:return discord_worker('diagnose')
        except subprocess.TimeoutExpired:raise RuntimeError('Discord accessibility check timed out. Run DiagnoseDiscord.bat on the PC.') from None
        finally:DISCORD_LOCK.release()
    elif kind=='discord_binding':
        key=body.get('id');combo=body.get('keys','')
        if key not in DISCORD_DEFAULTS or not isinstance(combo,str):raise ValueError('Invalid Discord button')
        combo='+'.join(x.strip().upper() for x in combo.split('+')) if combo.strip() else ''
        if combo:parse_hotkey(combo)
        bindings=dict(cfg.get('discord',{}))
        if combo and any(k!=key and v==combo for k,v in bindings.items()):raise ValueError('Another Discord button already uses this shortcut.')
        bindings[key]=combo;cfg['discord']=bindings;cfg['discord_bindings_version']=2;write_json(CONFIG,cfg)
    elif kind=='media':
        action=body.get('id')
        if action not in ('play','prev','next','seek'):raise ValueError('Invalid media action')
        if not MEDIA_LOCK.acquire(blocking=False):raise RuntimeError('A media command is already running. Wait a moment.')
        try:method=media_action(action,body.get('position'),cfg.get('media_input','auto'))
        finally:MEDIA_LOCK.release()
        return {'ok':True,'media_method':method}
    elif kind=='audio':
        mute=body.get('mute')
        if mute is not None and not isinstance(mute,bool):raise ValueError('Invalid mute state')
        if mute is None and body.get('volume') is None:raise ValueError('No audio change')
        apply_audio_change(body.get('id'),body.get('volume'),mute)
    elif kind=='preference':
        name=body.get('name');value=body.get('value')
        valid=(name=='auto_open' and isinstance(value,bool)) or (name=='discord_input' and value in ('scan','virtual','legacy','direct')) or (name=='media_input' and value in ('auto','scan','legacy','app_command'))
        if not valid:raise ValueError('Invalid preference')
        cfg[name]=value;write_json(CONFIG,cfg)
    else:return extra_action(body,cfg)
    return {'ok':True}

class Handler(BaseHTTPRequestHandler):
    server_version='Dekvoro/1.2.0'
    def log_message(self,fmt,*args):pass
    def valid_host(self):return self.headers.get('Host','') in (f'127.0.0.1:{PORT}',f'localhost:{PORT}')
    def authorized(self):
        expected='Bearer '+self.server.token
        return self.valid_host() and hmac.compare_digest(paired().get('token','').encode(),self.server.token.encode()) and hmac.compare_digest(self.headers.get('Authorization','').encode(),expected.encode())
    def send_bytes(self,status,data,ctype='application/json; charset=utf-8'):
        try:
            self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY')
            self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers();self.wfile.write(data)
        except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError):
            # USB cable/phone can close an HTTP request before its response arrives.
            self.close_connection=True
    def json(self,status,obj):self.send_bytes(status,json.dumps(obj,allow_nan=False).encode())
    def do_GET(self):
        path=urlsplit(self.path).path
        if not self.valid_host():return self.json(403,{'error':'Invalid host'})
        if path=='/':return self.send_bytes(200,WEB.read_bytes(),'text/html; charset=utf-8')
        if path=='/icon.png':return self.send_bytes(200,BRAND_ICON.read_bytes(),'image/png')
        if not self.authorized():return self.json(401,{'error':'Not paired'})
        if path=='/api/state':
            with LOCK:data=dict(STATE)
            cfg=load_config()
            data.update(protocol=PROTOCOL,computer=os.environ.get('COMPUTERNAME','Windows PC'),apps=public_apps(cfg),discord=[k for k,v in cfg.get('discord',{}).items() if v],discord_bindings=cfg.get('discord',{}),discord_input=cfg.get('discord_input','scan'),media_input=cfg.get('media_input','auto'),auto_open=cfg.get('auto_open',True))
            return self.json(200,data)
        return self.json(404,{'error':'Not found'})
    def do_POST(self):
        if not self.authorized():return self.json(401,{'error':'Not paired'})
        if self.headers.get('Origin') not in (None,f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}'):return self.json(403,{'error':'Invalid origin'})
        if urlsplit(self.path).path!='/api/action':return self.json(404,{'error':'Not found'})
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 1<=length<=512_000 or self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('Invalid request body')
            body=json.loads(self.rfile.read(length))
            if length>8192 and (not isinstance(body,dict) or body.get('type') not in ('backup_save','custom_icon_upload')):raise ValueError('Request too large')
            if isinstance(body,dict) and body.get('type') in ('preference','discord_binding'):
                with CONFIG_LOCK:out=handle_action(body,load_config())
            else:out=handle_action(body,load_config())
            return self.json(200,out)
        except (ValueError,KeyError,TypeError) as e:return self.json(400,{'error':str(e)})
        except subprocess.TimeoutExpired:return self.json(504,{'error':'Windows command timed out. No automatic retry was made.'})
        except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError):self.close_connection=True;return
        except Exception as e:return self.json(500,{'error':str(e)[:180] or 'Windows action failed'})

class DeckServer(ThreadingHTTPServer):
    def handle_error(self,request,client_address):
        if isinstance(sys.exc_info()[1],(BrokenPipeError,ConnectionResetError,ConnectionAbortedError)):return
        super().handle_error(request,client_address)

def serve(pair,adb):
    if not pair:raise RuntimeError('Pair your phone before starting the companion.')
    server=DeckServer(('127.0.0.1',PORT),Handler);server.token=pair['token'];server.action_lock=threading.Lock()
    for f in (metrics_loop,slow_metrics_loop,extra_metrics_loop,audio_loop,media_loop,discord_state_loop):
        threading.Thread(target=f,daemon=True).start()
    if adb:threading.Thread(target=adb_watch,args=(adb,pair),daemon=True).start()
    print(f'Dekvoro is running locally on port {PORT}. Keep this window running. Press Ctrl+C to stop.',flush=True)
    try:server.serve_forever(poll_interval=.5)
    except KeyboardInterrupt:pass
    finally:
        STOP.set();cancel_custom_app();server.server_close()
        with MEDIA_BRIDGE_LOCK:close_media_bridge()
        with DISCORD_BRIDGE_LOCK:close_discord_bridge()
        if adb and pair.get('serial'):
            try:run([adb,'-s',pair['serial'],'reverse','--remove',f'tcp:{PORT}'])
            except Exception:pass

def main():
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['pair','serve','config','open','unpair']);args=parser.parse_args()
    if not WIN:raise RuntimeError('This launcher is for Windows 10/11.')
    load_config();adb=find_adb();pair=paired()
    if args.mode=='config':os.startfile(str(CONFIG));return
    if args.mode=='unpair':
        if adb and pair.get('serial'):
            try:run([adb,'-s',pair['serial'],'reverse','--remove',f'tcp:{PORT}'])
            except Exception:pass
        PAIR.unlink(missing_ok=True);print('Previous pairing removed.');return
    if not adb:raise RuntimeError('ADB not found. Run Setup first or place official platform-tools inside the project.')
    if args.mode=='pair':
        print('Connect your phone by USB, enable USB debugging and accept its authorization prompt.')
        online=[s for s,state in devices(adb).items() if state=='device' and ':' not in s]
        if not online:raise RuntimeError('No authorized USB Android phone detected.')
        for i,s in enumerate(online,1):print(f'{i}. {s}')
        ix=input('Select phone number: ').strip()
        if not ix.isdigit() or not 1<=int(ix)<=len(online):raise ValueError('Invalid selection')
        if input('Pair this phone to control your PC? Type YES: ').strip()!='YES':return
        pair={'serial':online[int(ix)-1],'token':secrets.token_urlsafe(32)};write_json(PAIR,pair)
        print('Paired. Starting the USB companion...');serve(pair,adb)
    elif args.mode=='open':
        if not pair:raise RuntimeError('Pair first.')
        launch_phone(adb,pair['serial'],pair,load_config(),True)
    else:serve(pair,adb)

if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,subprocess.SubprocessError) as e:
        print('Dekvoro:',str(e),file=sys.stderr);sys.exit(1)
