"""Local Discord accessibility worker. No focus changes, app injection, or account tokens.

Executed in a bounded subprocess by the companion. Diagnostic mode never invokes a control.
Only recognized voice buttons in genuine Discord desktop windows are considered.
"""
import argparse
import ctypes
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from dataclasses import dataclass, replace

NAMES={
    'Microphone':{'mute','unmute','mute microphone','unmute microphone','toggle mute','toggle microphone','microphone mute','microphone unmute','mute your microphone','unmute your microphone','mute self','unmute self'},
    'Deafen':{'deafen','undeafen','toggle deafen','deafen yourself','undeafen yourself','deafen self','undeafen self'},
    'Screen sharing':{'share your screen','share screen','screen share','screen sharing','start screen share','start screen sharing','stop sharing screen','stop sharing your screen','stop screen sharing','stop screen share','stop streaming','start streaming','stream your screen'},
    'Disconnect':{'disconnect','disconnect from voice','disconnect from voice channel','disconnect from call','leave voice channel','leave call','end call','hang up'},
}
PROCESS_NAMES={'discord.exe','discordptb.exe','discordcanary.exe','discorddevelopment.exe'}
# Strip only a recognized keyboard hint (not arbitrary parenthesized user names).
KEY_TOKEN=r'(?:ctrl|control|alt|shift|win|windows|cmd|command|option|meta|f(?:[1-9]|1[0-9]|2[0-4])|[a-z0-9]|space|enter|escape|esc)'
KEY_HINT=re.compile(r'\s*[\(\[]\s*(?:'+KEY_TOKEN+r'\s*\+\s*)+'+KEY_TOKEN+r'\s*[\)\]]\s*$',re.I)
def normalize(name):
    if not isinstance(name,str):return ''
    s=' '.join(name.replace('\u200e','').replace('\u200f','').replace('\u200b','').split()).casefold()
    s=KEY_HINT.sub('',s)
    # Electron sometimes adds the shortcut as a comma-separated hint.
    s=re.sub(r',\s*(?:'+KEY_TOKEN+r'\s*\+\s*)+'+KEY_TOKEN+r'\s*$','',s,flags=re.I)
    return s.strip()
def classify(name):
    label=normalize(name)
    for action,names in NAMES.items():
        if label in names:return action,label
    return None,None

@dataclass
class Candidate:
    action:str
    label:str
    window:int
    rect:tuple
    enabled:bool
    offscreen:bool
    patterns:tuple=()
    element:object=None

def near(a,b):
    if a.window!=b.window or len(a.rect)!=4 or len(b.rect)!=4:return False
    ax,ay,aw,ah=a.rect;bx,by,bw,bh=b.rect
    if not(aw>0 and ah>0 and bw>0 and bh>0):return False
    # Neighboring controls in the self voice strip; distance permits different DPI.
    return abs(ax+aw/2-bx-bw/2)<=max(280,5*max(aw,bw)) and abs(ay+ah/2-by-bh/2)<=max(65,2*max(ah,bh))

def choose(candidates,action):
    visible=[c for c in candidates if not c.offscreen]
    usable=[c for c in visible if c.enabled]
    matches=[c for c in usable if c.action==action]
    if not matches:return None,'not_exposed'
    if action in ('Microphone','Deafen'):
        peer='Deafen' if action=='Microphone' else 'Microphone'
        anchored=[c for c in matches if any(p.action==peer and near(c,p) for p in visible)]
        if len(anchored)==1:return anchored[0],'voice_strip'
        if len(anchored)>1:return None,'ambiguous'
        # An explicit self/microphone label may be safe without geometry. Generic Mute is not.
        explicit=[c for c in matches if 'microphone' in c.label or 'yourself' in c.label or ' self' in c.label]
        if len(explicit)==1 and len(matches)==1:return explicit[0],'explicit'
        if len(matches)==1 and sum(p.action==peer and p.window==matches[0].window for p in visible)==1:
            return matches[0],'unique_voice_pair'
        return None,'ambiguous' if len(matches)>1 else 'no_voice_pair'
    if len(matches)==1:
        c=matches[0]
        if c.label not in ('disconnect','end call','hang up') or any(p.window==c.window and p.action in ('Screen sharing','Microphone','Deafen') for p in usable):
            return c,'unique'
        return None,'no_voice_pair'
    # Multiple voice action buttons: choose only a unique one next to another voice action.
    peers={'Microphone','Deafen','Screen sharing','Disconnect'}-{action}
    anchored=[c for c in matches if any(p.action in peers and near(c,p) for p in usable)]
    if len(anchored)==1:return anchored[0],'voice_strip'
    return None,'ambiguous'

def summary(candidates,meta):
    result=dict(meta)
    result['controls']={}
    for action in NAMES:
        selected,reason=choose(candidates,action)
        result['controls'][action]={'visible':sum(c.action==action and c.enabled and not c.offscreen for c in candidates),
            'matched':sum(c.action==action for c in candidates),'ready':selected is not None,'reason':reason,
            'patterns':list(selected.patterns) if selected else []}
    return result

def discord_windows():
    """Enumerate visible top-level Discord windows and their Chromium renderer children."""
    import psutil
    from ctypes import wintypes as wt
    u=ctypes.WinDLL('user32',use_last_error=True)
    cb=ctypes.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    u.EnumWindows.argtypes=[cb,wt.LPARAM];u.EnumWindows.restype=wt.BOOL
    u.EnumChildWindows.argtypes=[wt.HWND,cb,wt.LPARAM];u.EnumChildWindows.restype=wt.BOOL
    u.IsWindowVisible.argtypes=[wt.HWND];u.IsWindowVisible.restype=wt.BOOL
    u.IsIconic.argtypes=[wt.HWND];u.IsIconic.restype=wt.BOOL
    u.GetWindowThreadProcessId.argtypes=[wt.HWND,ctypes.POINTER(wt.DWORD)];u.GetWindowThreadProcessId.restype=wt.DWORD
    u.GetClassNameW.argtypes=[wt.HWND,wt.LPWSTR,ctypes.c_int];u.GetClassNameW.restype=ctypes.c_int
    names={p.info['pid']:str(p.info.get('name') or '').lower() for p in psutil.process_iter(['pid','name'])}
    def is_discord(hwnd):
        pid=wt.DWORD()
        u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        return names.get(pid.value) in PROCESS_NAMES
    windows=[];minimized=0
    @cb
    def visit(hwnd,_):
        nonlocal minimized
        if not u.IsWindowVisible(hwnd) or not is_discord(hwnd):return True
        if u.IsIconic(hwnd):minimized+=1;return True
        children=[]
        @cb
        def child(h,_):
            buf=ctypes.create_unicode_buffer(128);u.GetClassNameW(h,buf,len(buf))
            if buf.value=='Chrome_RenderWidgetHostHWND' and is_discord(h) and u.IsWindowVisible(h):children.append(int(h))
            return len(children)<3
        u.EnumChildWindows(hwnd,child,0)
        windows.append((int(hwnd),children))
        return len(windows)<6
    u.EnumWindows(visit,0)
    return windows,minimized

def warm_accessibility(handles):
    """Request the existing MSAA client provider; does not invoke, focus or modify it."""
    from ctypes import wintypes as wt
    from comtypes import GUID,IUnknown
    ole=ctypes.OleDLL('oleacc')
    fn=ole.AccessibleObjectFromWindow
    fn.argtypes=[wt.HWND,wt.DWORD,ctypes.POINTER(GUID),ctypes.POINTER(ctypes.POINTER(IUnknown))]
    iid=GUID('{618736E0-3C3D-11CF-810C-00AA00389B71}')
    for hwnd in handles:
        ptr=ctypes.POINTER(IUnknown)()
        try:fn(hwnd,0xFFFFFFFC,ctypes.byref(iid),ctypes.byref(ptr))
        except (OSError,ValueError):pass
        finally:del ptr

def capture(context=None):
    if sys.platform!='win32':raise RuntimeError('Windows is required')
    sys.coinit_flags=0  # MTA, in this dedicated process before COM import.
    import comtypes.client
    import comtypes
    windows,minimized=discord_windows()
    meta={'windows':len(windows),'minimized':minimized,'renderers':sum(len(c) for _,c in windows),'buttons_scanned':0,'scan_errors':0}
    if not windows:return [],meta,None
    # The long-running worker keeps the same COM provider across commands.
    context={} if context is None else context
    if 'ui' not in context:
        dll=pathlib.Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'UIAutomationCore.dll'
        lib=comtypes.client.GetModule(str(dll))
        ui=comtypes.client.CreateObject('{FF48DBA4-60EF-4201-AA87-54103EEF594E}',interface=lib.IUIAutomation)
        context.update(lib=lib,ui=ui)
    else:
        lib=context['lib'];ui=context['ui']
    # Cache name, rectangle and state together to reduce cross-process calls.
    prop_name=30005;prop_enabled=30010;prop_offscreen=30022;prop_rect=30001
    prop_type=30003
    patterns=(('invoke',getattr(lib,'UIA_IsInvokePatternAvailablePropertyId',30031)),
              ('toggle',getattr(lib,'UIA_IsTogglePatternAvailablePropertyId',30041)),
              ('legacy',getattr(lib,'UIA_IsLegacyIAccessiblePatternAvailablePropertyId',30090)))
    # Button and checkbox roles; the latter may expose a Toggle pattern.
    condition=ui.CreateOrCondition(ui.CreatePropertyCondition(prop_type,50000),ui.CreatePropertyCondition(prop_type,50002))
    cache=ui.CreateCacheRequest()
    for prop in (prop_name,prop_enabled,prop_offscreen,prop_rect,*[p for _,p in patterns]):cache.AddProperty(prop)
    results=[];seen=set()
    def value(element,prop,default=None):
        try:
            result=element.GetCachedPropertyValue(prop)
            return getattr(result,'value',result)
        except (comtypes.COMError,ValueError,TypeError):return default
    def scan(hwnd,window):
        added=0
        try:
            root=ui.ElementFromHandle(hwnd)
            collection=root.FindAllBuildCache(4,condition,cache)
            count=min(int(collection.Length),2500)
            meta['buttons_scanned']+=count
            for i in range(count):
                el=collection.GetElement(i)
                action,label=classify(value(el,prop_name,''))
                if not action:continue
                try:rid=tuple(el.GetRuntimeId())
                except Exception:rid=()
                rect=value(el,prop_rect,())
                try:rect=tuple(float(x) for x in rect)
                except (ValueError,TypeError):rect=()
                if len(rect)!=4:rect=()
                key=(window,rid) if rid else (window,action,label,rect)
                if key in seen:continue
                seen.add(key);added+=1
                results.append(Candidate(action,label,window,rect,value(el,prop_enabled,False) in (True,1,-1),
                    value(el,prop_offscreen,True) not in (False,0),tuple(n for n,p in patterns if value(el,p,False) in (True,1,-1)),el))
        except (comtypes.COMError,ValueError,TypeError,AttributeError):meta['scan_errors']+=1
        return added
    for hwnd,children in windows:
        # Chromium can lazily enable its tree in response to an accessibility request.
        try:warm_accessibility(children[:1] or [hwnd])
        except Exception:meta['scan_errors']+=1
        before=len(results);scan(hwnd,hwnd)
        if len(results)==before:
            for child in children[:2]:scan(child,hwnd)
    return results,meta,lib

def invoke_once(candidate,lib):
    # Resolving a pattern is read-only. Once a method is called, never fall
    # back or retry (the first toggle might already have taken effect).
    el=candidate.element
    routes=[('toggle',10015,getattr(lib,'IUIAutomationTogglePattern',None),'Toggle'),('invoke',10000,getattr(lib,'IUIAutomationInvokePattern',None),'Invoke'),('legacy',10018,getattr(lib,'IUIAutomationLegacyIAccessiblePattern',None),'DoDefaultAction')]
    if candidate.action not in ('Microphone','Deafen'):routes=[routes[1],routes[0],routes[2]]
    for name,pid,interface,method in routes:
        if interface is None:continue
        try:
            raw=el.GetCurrentPattern(pid)
            if not raw:continue
            pattern=raw.QueryInterface(interface)
        except Exception:continue
        try:getattr(pattern,method)()
        except Exception:return {'ok':False,'error':'Discord did not confirm the accessibility action. No retry was sent.','code':'invoke_failed'}
        return {'ok':True,'method':name}
    return {'ok':False,'error':'Discord exposed the button but no supported action pattern.','code':'no_pattern'}

VOICE_UNKNOWN={'muted':None,'deafened':None}

def read_property(element,pid):
    result=element.GetCurrentPropertyValue(pid)
    return getattr(result,'value',result)

def refresh_candidate(candidate):
    """Revalidate the cached element, not the entire application tree."""
    try:
        if sys.platform=='win32':
            from ctypes import wintypes as wt
            u=ctypes.windll.user32
            for name in ('IsWindow','IsWindowVisible','IsIconic'):
                getattr(u,name).argtypes=[wt.HWND];getattr(u,name).restype=wt.BOOL
            if not u.IsWindow(candidate.window) or not u.IsWindowVisible(candidate.window) or u.IsIconic(candidate.window):return None
        el=candidate.element
        action,label=classify(read_property(el,30005))
        if action!=candidate.action:return None
        enabled=read_property(el,30010) in (True,1,-1)
        offscreen=read_property(el,30022) not in (False,0)
        try:rect=tuple(float(x) for x in read_property(el,30001))
        except Exception:rect=candidate.rect
        if len(rect)!=4:rect=()
        return replace(candidate,label=label,enabled=enabled,offscreen=offscreen,rect=rect)
    except Exception:return None

def candidate_state(candidate,lib):
    if not candidate or candidate.offscreen:return None
    label=candidate.label
    if candidate.action=='Microphone':
        if label.startswith('unmute') or label=='microphone unmute':return True
        if label.startswith('mute') or label=='microphone mute':return False
        generic=label in ('toggle mute','toggle microphone')
    elif candidate.action=='Deafen':
        if label.startswith('undeafen'):return True
        if label.startswith('deafen'):return False
        generic=label=='toggle deafen'
    else:return None
    # Only an unambiguous toggle-mute/deafen label can use the toggle state.
    if generic:
        try:
            raw=candidate.element.GetCurrentPattern(10015)
            if raw:
                pattern=raw.QueryInterface(lib.IUIAutomationTogglePattern)
                state=int(pattern.CurrentToggleState)
                if state in (0,1):return state==1
        except Exception:pass
    return None

def voice_state(candidates,lib):
    # Read disabled self controls too (e.g. the mic while deafened), but never
    # enable them or invoke them. Still demand unique/anchored identification.
    visible=[replace(c,enabled=True) for c in candidates if not c.offscreen]
    mic,_=choose(visible,'Microphone');deafen,_=choose(visible,'Deafen')
    return {'muted':candidate_state(mic,lib),'deafened':candidate_state(deafen,lib)}

def process_capture(candidates,meta,lib,action):
    if action=='diagnose':return {'ok':True,'report':summary(candidates,meta),'voice_state':voice_state(candidates,lib)}
    if not meta['windows']:return {'ok':False,'code':'no_window','error':'Open the Discord desktop window (not minimized) and try again. No focus switch was made.'}
    if not meta['buttons_scanned']:return {'ok':False,'code':'no_tree','error':'Discord did not expose its accessibility tree. Try EnableDiscordAccessibility.bat, then DiagnoseDiscord.bat.'}
    selected,reason=choose(candidates,action)
    if selected is None:
        errors={'not_exposed':'Discord did not expose this voice control. Run DiagnoseDiscord.bat.',
                'ambiguous':'Multiple possible Discord voice buttons found. No action was sent. Run DiagnoseDiscord.bat.',
                'no_voice_pair':'Could not safely identify your own voice controls. Run DiagnoseDiscord.bat.'}
        return {'ok':False,'code':reason,'error':errors[reason]}
    return invoke_once(selected,lib)

class DiscordSession:
    """One COM apartment, one UIA provider and a short-lived control cache.

    Polling normally reads only already identified controls. A scan is needed
    when Discord opens/replaces its view, a control is unavailable, or a
    requested control cannot be safely identified from the cache.
    """
    def __init__(self,capture_func=None,refresh_func=None,clock=None):
        self.context={}
        self.capture_func=capture_func or (lambda:capture(self.context))
        self.refresh_func=refresh_func or refresh_candidate
        self.clock=clock or time.monotonic
        self.candidates=[]
        self.meta={'windows':0,'buttons_scanned':0}
        self.lib=None
        self.last_scan=None
    def scan(self):
        self.candidates,self.meta,self.lib=self.capture_func()
        self.last_scan=self.clock()
    def live(self):
        before=self.voice_count(self.candidates)
        updated=[]
        for c in self.candidates:
            item=self.refresh_func(c)
            if item is not None:updated.append(item)
        self.candidates=updated
        if self.voice_count(updated)<before:self.last_scan=None
        return updated
    def voice_count(self,candidates):
        visible=[replace(c,enabled=True) for c in candidates if not c.offscreen]
        return sum(choose(visible,a)[0] is not None for a in ('Microphone','Deafen'))
    def request(self,action):
        if action not in (*NAMES,'state','diagnose'):return {'ok':False,'error':'Invalid accessibility request'}
        try:
            if action=='diagnose':
                self.scan()
                return process_capture(self.candidates,self.meta,self.lib,action)
            if self.last_scan is None:
                self.scan()
            else:
                self.live()
                # Status never does a full subtree scan when the cached voice strip
                # is still valid; retry missing/stale strips at a low rate.
                if action=='state':
                    if self.last_scan is None or (self.voice_count(self.candidates)<2 and self.clock()-self.last_scan>=4):
                        self.scan()
                elif choose(self.candidates,action)[0] is None:
                    # A user action may need a newly visible voice button (e.g. Share Screen).
                    self.scan()
            if action=='state':
                return {'ok':True,'voice_state':voice_state(self.candidates,self.lib)}
            before=voice_state(self.candidates,self.lib)
            result=process_capture(self.candidates,self.meta,self.lib,action)
            if result.get('ok'):
                # The invoke has already been sent. Query only, never send it twice.
                self.live()
                after=voice_state(self.candidates,self.lib)
                field={'Microphone':'muted','Deafen':'deafened'}.get(action)
                if field and before[field] is not None and after[field] is before[field]:
                    # Give asynchronous UI updates a brief chance, without a long
                    # blocking confirmation loop. The next live poll will follow.
                    time.sleep(.10)
                    self.live();after=voice_state(self.candidates,self.lib)
                result['voice_state']=after
            return result
        except Exception as exc:
            self.candidates=[]
            self.last_scan=self.clock()
            return {'ok':False,'code':'provider_error','voice_state':dict(VOICE_UNKNOWN),'error':'Windows accessibility provider could not respond ('+type(exc).__name__+'). Run DiagnoseDiscord.bat.'}

def worker(action):
    # Keep the standalone diagnostic/action CLI working as before.
    try:candidates,meta,lib=capture()
    except Exception as exc:
        return {'ok':False,'code':'provider_error','error':'Windows accessibility provider could not initialize ('+type(exc).__name__+'). Run DiagnoseDiscord.bat.'}
    return process_capture(candidates,meta,lib,action)

def serve_worker():
    session=DiscordSession()
    for line in sys.stdin:
        try:
            action=json.loads(line).get('action')
            result=session.request(action)
        except Exception:
            result={'ok':False,'error':'Invalid accessibility worker request'}
        print(json.dumps(result,ensure_ascii=True),flush=True)
    return 0

def launch_accessible():
    """Explicit, optional one-time launch from the owner's PC, never a deck command."""
    if sys.platform!='win32':print('Windows is required.');return 1
    import psutil
    if any(str(p.info.get('name') or '').lower() in PROCESS_NAMES for p in psutil.process_iter(['name'])):
        print('Discord is running. Quit Discord fully using its system-tray icon, then rerun this helper.');return 1
    base=pathlib.Path(os.environ.get('LOCALAPPDATA',''))
    choices=[]
    for folder,exe in (('Discord','Discord.exe'),('DiscordPTB','DiscordPTB.exe'),('DiscordCanary','DiscordCanary.exe'),('DiscordDevelopment','DiscordDevelopment.exe')):
        for p in (base/folder).glob('app-*/'+exe):
            try:
                if p.is_file() and p.resolve().is_relative_to((base/folder).resolve()):choices.append((folder,p))
            except OSError:pass
    if not choices:print('No standard Discord desktop installation found. Use your normal Discord shortcut with --force-renderer-accessibility.');return 1
    # Prefer stable Discord, then latest installed version by numeric directory.
    order=['Discord','DiscordPTB','DiscordCanary','DiscordDevelopment']
    choices.sort(key=lambda x:(-order.index(x[0]),tuple(int(n) for n in re.findall(r'\d+',x[1].parent.name))),reverse=True)
    subprocess.Popen([str(choices[0][1]),'--force-renderer-accessibility'],shell=False)
    print('Launched Discord with the Chromium accessibility flag for this session. No account or launch settings were edited.')
    return 0

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=[*NAMES,'diagnose','diagnose-local','launch-accessible','serve'])
    args=parser.parse_args()
    if args.action=='serve':return serve_worker()
    if args.action=='launch-accessible':return launch_accessible()
    if args.action=='diagnose-local':
        print('Dekvoro Discord diagnostic (read-only)',flush=True)
        try:
            p=subprocess.run([sys.executable,str(pathlib.Path(__file__).resolve()),'diagnose'],capture_output=True,text=True,timeout=20,encoding='utf-8',errors='replace')
            print(p.stdout.strip() or 'Accessibility worker returned no diagnostic output.')
        except subprocess.TimeoutExpired:print('Discord accessibility query timed out after 20 seconds.')
        print('No Discord controls or keyboard shortcuts were invoked.')
        return 0
    result=worker(args.action)
    print(json.dumps(result,ensure_ascii=True),flush=True)
    return 0 if result.get('ok') else 1
if __name__=='__main__':raise SystemExit(main())
