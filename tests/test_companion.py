import json, pathlib, secrets, sys, tempfile, threading, unittest, urllib.request, urllib.error
from unittest.mock import patch, AsyncMock, Mock
from http.server import ThreadingHTTPServer
from html.parser import HTMLParser
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'windows'))
import deck

class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.token=secrets.token_urlsafe(32)
        self.tmp=pathlib.Path(self.temp.name)
        self.patches=[patch.object(deck,'DATA',self.tmp),patch.object(deck,'CONFIG',self.tmp/'config.json'),patch.object(deck,'PAIR',self.tmp/'pair.json')]
        for p in self.patches:p.start()
        deck.write_json(deck.PAIR,{'serial':'test','token':self.token})
        self.server=ThreadingHTTPServer(('127.0.0.1',0),deck.Handler)
        self.server.token=self.token;self.server.action_lock=threading.Lock()
        self.port=self.server.server_address[1];self.patches.append(patch.object(deck,'PORT',self.port));self.patches[-1].start()
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close()
        self.thread.join(timeout=2)
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def call(self,path='/',token=None,data=None,headers=None):
        h=dict(headers or {})
        if token is not None:h['Authorization']='Bearer '+token
        if data is not None:h['Content-Type']='application/json'
        req=urllib.request.Request('http://127.0.0.1:'+str(self.port)+path,None if data is None else json.dumps(data).encode(),h)
        try:r=urllib.request.urlopen(req,timeout=2)
        except urllib.error.HTTPError as e:r=e
        with r:return r.code,r.read()
    def test_ui(self):
        code,data=self.call()
        self.assertEqual(code,200);self.assertIn(b'Dekvoro',data)
    def test_brand_icon_public_and_ui_clean(self):
        code,data=self.call('/icon.png')
        self.assertEqual(code,200);self.assertTrue(data.startswith(b'\x89PNG\r\n\x1a\n'))
        code,html=self.call('/')
        self.assertIn(b'<title>Dekvoro</title>',html)
        self.assertIn(b'<img class="logo" src="/icon.png"',html)
        self.assertNotIn(b'Dekvoro v1.2.0',html)
        self.assertNotIn(b'preview-badge',html)
        self.assertEqual(self.call('/icon.png',headers={'Host':'not-local.example'})[0],403)
    def test_missing_token(self):self.assertEqual(self.call('/api/state')[0],401)
    def test_wrong_token(self):self.assertEqual(self.call('/api/state','wrong')[0],401)
    def test_state(self):
        code,data=self.call('/api/state',self.token)
        self.assertEqual(code,200);self.assertEqual(json.loads(data)['protocol'],1)
    def test_host(self):self.assertEqual(self.call('/api/state',self.token,headers={'Host':'not-local.example'})[0],403)
    def test_cross_origin(self):self.assertEqual(self.call('/api/action',self.token,{'type':'hotkey','keys':'F9'},{'Origin':'https://example.com'})[0],403)
    def test_action_dispatch(self):
        with patch.object(deck,'hotkey') as f:
            self.assertEqual(self.call('/api/action',self.token,{'type':'hotkey','keys':'CTRL+SHIFT+S'})[0],200)
            f.assert_called_once_with('CTRL+SHIFT+S')
    def test_unknown_action(self):self.assertEqual(self.call('/api/action',self.token,{'type':'shell','command':'x'})[0],400)
    def test_invalid_key(self):self.assertEqual(self.call('/api/action',self.token,{'type':'hotkey','keys':'CTRL+BAD'})[0],400)
    def test_pref(self):
        self.assertEqual(self.call('/api/action',self.token,{'type':'preference','name':'auto_open','value':False})[0],200)
        self.assertFalse(deck.load_config()['auto_open'])
    def test_revoked_token(self):
        deck.PAIR.unlink()
        self.assertEqual(self.call('/api/state',self.token)[0],401)

    def test_discord_migration(self):
        old={'discord':{'Microphone':'CTRL+SHIFT+M','Deafen':'F8','Screen sharing':'','Disconnect':''}}
        deck.write_json(deck.CONFIG,old)
        c=deck.load_config()
        self.assertEqual(c['discord']['Microphone'],'CTRL+ALT+SHIFT+F9')
        self.assertEqual(c['discord']['Deafen'],'F8')
        self.assertEqual(c['discord_bindings_version'],2)
    def test_discord_edit(self):
        code,data=self.call('/api/action',self.token,{'type':'discord_binding','id':'Microphone','keys':'ctrl+alt+f8'})
        self.assertEqual(code,200)
        self.assertEqual(deck.load_config()['discord']['Microphone'],'CTRL+ALT+F8')
        self.assertEqual(json.loads(self.call('/api/state',self.token)[1])['discord_bindings']['Microphone'],'CTRL+ALT+F8')
    def test_discord_duplicate(self):
        data={'type':'discord_binding','id':'Microphone','keys':'CTRL+ALT+SHIFT+F10'}
        self.assertEqual(self.call('/api/action',self.token,data)[0],400)
    def test_audio_immediate_state(self):
        with patch.object(deck,'set_audio') as f, patch.dict(deck.STATE,{'audio':[{'id':'master','volume':20,'muted':False}]}):
            self.assertEqual(self.call('/api/action',self.token,{'type':'audio','id':'master','volume':67})[0],200)
            f.assert_called_once_with('master',67,None)
            self.assertEqual(deck.STATE['audio'][0]['volume'],67)

    def test_compatibility_modes(self):
        for name,value in [('discord_input','direct'),('media_input','app_command')]:
            self.assertEqual(self.call('/api/action',self.token,{'type':'preference','name':name,'value':value})[0],200)
            self.assertEqual(deck.load_config()[name],value)
        self.assertEqual(self.call('/api/action',self.token,{'type':'preference','name':'discord_input','value':'unknown'})[0],400)
    def test_discord_scan_dispatch(self):
        with patch.object(deck,'hotkey') as key:
            self.assertEqual(self.call('/api/action',self.token,{'type':'discord','id':'Microphone'})[0],200)
            key.assert_called_once_with('CTRL+ALT+SHIFT+F9',mode='scan',hold=.20)
    def test_discord_direct_dispatch(self):
        self.call('/api/action',self.token,{'type':'preference','name':'discord_input','value':'direct'})
        with patch.object(deck,'discord_direct',return_value={'discord_voice':{'muted':True,'deafened':False,'revision':1}}) as invoke,patch.object(deck,'hotkey') as key:
            code,data=self.call('/api/action',self.token,{'type':'discord','id':'Microphone'})
            self.assertEqual(code,200);self.assertTrue(json.loads(data)['discord_voice']['muted'])
            invoke.assert_called_once_with('Microphone')
            key.assert_not_called()

    def test_app_refresh_response(self):
        apps=[{'id':'start_test','name':'Epic Games Launcher','source':'Start menu'}]
        with patch.object(deck,'public_apps',return_value=apps) as f:
            code,data=self.call('/api/action',self.token,{'type':'refresh_apps'})
            self.assertEqual(code,200);self.assertEqual(json.loads(data)['apps'],apps)
            self.assertTrue(f.call_args.kwargs['refresh'])

    def test_custom_app_api_requires_local_selection(self):
        with patch.object(deck,'begin_custom_app') as begin:
            self.assertEqual(self.call('/api/action',None,{'type':'custom_app_begin'})[0],401)
            self.assertEqual(self.call('/api/action',self.token,{'type':'custom_app_begin','path':'C:/private.exe'})[0],400)
            self.assertEqual(self.call('/api/action',self.token,{'type':'custom_app_begin','args':['bad']})[0],400)
            begin.assert_not_called()

    def test_custom_app_picker_registers_and_launches_by_id(self):
        import time
        exe=self.tmp/'Portable Tool.exe';exe.write_bytes(b'mock')
        proc=Mock(returncode=0)
        release=threading.Event()
        proc.communicate.side_effect=lambda **kw: (release.wait(3) and json.dumps({'path':str(exe)}) or '',None)
        with patch.object(deck,'WIN',True),patch.object(deck,'APP_PICKER_JOB',None),patch.object(deck,'APP_PICKER_PROCESS',None),patch.object(deck,'app_catalog',side_effect=lambda cfg,refresh=False:cfg['apps']),patch.object(deck.subprocess,'Popen',return_value=proc) as popen:
            code,raw=self.call('/api/action',self.token,{'type':'custom_app_begin'})
            self.assertEqual(code,200);job=json.loads(raw)
            self.assertEqual(job['status'],'pending')
            self.assertEqual(popen.call_args.args[0],[sys.executable,str(deck.HERE/'app_picker.py')])
            # Two requests while pending never spawn a second picker.
            self.assertEqual(json.loads(self.call('/api/action',self.token,{'type':'custom_app_begin'})[1])['job'],job['job'])
            popen.assert_called_once()
            release.set()
            for _ in range(50):
                code,raw=self.call('/api/action',self.token,{'type':'custom_app_status','job':job['job']})
                result=json.loads(raw)
                if result['status']!='pending':break
                time.sleep(.02)
            self.assertEqual(code,200);self.assertEqual(result['status'],'added')
            ident=result['app']['id'];self.assertTrue(ident.startswith('custom_'))
            self.assertNotIn(str(exe).encode(),raw)
            self.assertEqual(deck.load_config()['apps'][ident]['path'],str(exe.resolve()))
            self.assertEqual(deck.register_local_app(str(exe))['id'],ident)
            # The selection does not execute anything; only a deliberate app action does.
            popen.assert_called_once()
            code,raw=self.call('/api/state',self.token)
            self.assertEqual(code,200);self.assertNotIn(str(exe).encode(),raw)
            self.assertIn(ident.encode(),raw)
            self.assertEqual(self.call('/api/action',self.token,{'type':'app','id':ident})[0],200)
            popen.assert_called_with([str(exe.resolve())],cwd=str(exe.resolve().parent),shell=False,creationflags=0)
            exe.unlink()
            self.assertEqual(self.call('/api/action',self.token,{'type':'app','id':ident})[0],400)
            self.assertEqual(popen.call_count,2)

    def test_custom_app_cancel_does_not_register(self):
        exe=self.tmp/'Cancelled.exe';exe.touch();release=threading.Event();done=threading.Event()
        proc=Mock(returncode=0)
        def communicate(**kw):
            release.wait(3);done.set();return json.dumps({'path':str(exe)}),None
        proc.communicate.side_effect=communicate
        proc.terminate.side_effect=release.set
        with patch.object(deck,'WIN',True),patch.object(deck,'APP_PICKER_JOB',None),patch.object(deck,'APP_PICKER_PROCESS',None),patch.object(deck.subprocess,'Popen',return_value=proc):
            job=deck.begin_custom_app()['job']
            self.assertEqual(deck.cancel_custom_app(job)['status'],'cancelled')
            self.assertTrue(done.wait(2));proc.terminate.assert_called_once()
            self.assertEqual(deck.custom_app_status(job)['status'],'cancelled')
            self.assertFalse(any(k.startswith('custom_') for k in deck.load_config()['apps']))

    def test_custom_app_invalid_file_rejected(self):
        wrong=self.tmp/'script.bat';wrong.touch()
        for path in ('relative.exe',str(wrong),str(self.tmp/'missing.exe'),'C:/bad.exe --arg',None):
            with self.assertRaises(ValueError):deck.register_local_app(path)

    def test_timeout_is_sanitized(self):
        import subprocess
        with patch.object(deck,'handle_action',side_effect=subprocess.TimeoutExpired(['sensitive-long-command'],3)):
            code,data=self.call('/api/action',self.token,{'type':'discord','id':'Microphone'})
            self.assertEqual(code,504)
            self.assertNotIn(b'sensitive-long-command',data)
            self.assertIn(b'timed out',data)
    def test_discord_single_flight(self):
        deck.DISCORD_LOCK.acquire()
        try:
            code,data=self.call('/api/action',self.token,{'type':'discord','id':'Microphone'})
            self.assertEqual(code,500)
            self.assertIn(b'already running',data)
        finally:deck.DISCORD_LOCK.release()
    def test_direct_mode_migration(self):
        deck.write_json(deck.CONFIG,{'discord_bindings_version':2,'discord_input':'accessibility'})
        self.assertEqual(deck.load_config()['discord_input'],'direct')

    def test_macro_prevalidates_every_step(self):
        with patch.object(deck,'hotkey') as key:
            body={'type':'macro_start','steps':[{'type':'hotkey','keys':'F9'},{'type':'shell','command':'anything'}]}
            self.assertEqual(self.call('/api/action',self.token,body)[0],400)
            key.assert_not_called()

    def test_macro_order_and_cancel(self):
        import time
        with patch.object(deck,'hotkey') as key,patch.object(deck,'apply_audio_change') as audio:
            body={'type':'macro_start','steps':[{'type':'hotkey','keys':'F9'},{'type':'audio','id':'master','volume':15}]}
            self.assertEqual(self.call('/api/action',self.token,body)[0],200)
            for _ in range(100):
                if deck.STATE['macro']['status']=='done':break
                time.sleep(.01)
            key.assert_called_once_with('F9');audio.assert_called_once_with('master',15,None)
            self.assertEqual(deck.STATE['macro']['status'],'done')
        with patch.object(deck,'hotkey') as key:
            body={'type':'macro_start','steps':[{'type':'wait','ms':1500},{'type':'hotkey','keys':'F9'}]}
            self.assertEqual(self.call('/api/action',self.token,body)[0],200)
            self.assertEqual(self.call('/api/action',self.token,{'type':'macro_cancel'})[0],200)
            for _ in range(100):
                if deck.STATE['macro']['status']=='cancelled':break
                time.sleep(.01)
            self.assertEqual(deck.STATE['macro']['status'],'cancelled');key.assert_not_called()

    def test_backup_roundtrip_excludes_private_data(self):
        cfg=deck.load_config();cfg['apps']['private']={'name':'Private PC app','path':'C:/private/path.exe'};deck.write_json(deck.CONFIG,cfg)
        layout={'version':1,'manualId':'main','settings':{'accent':'#a7baff','ambient':60,'token':self.token},'profiles':[{'id':'main','name':'Gaming','rules':['game.exe'],'widgets':[{'id':'cpu','wide':True}],'apps':[{'name':'Open','type':'app','id':'private','icon':'home'}],'custom':[{'name':'Macro','type':'macro','icon':'keyboard','steps':[{'type':'hotkey','keys':'F9'}]}]}]}
        code,raw=self.call('/api/action',self.token,{'type':'backup_save','layout':layout});self.assertEqual(code,200,raw)
        ident=json.loads(raw)['id'];saved=(self.tmp/'backups'/(ident+'.json')).read_text()
        self.assertNotIn(self.token,saved);self.assertNotIn('C:/private/path.exe',saved)
        self.assertEqual(json.loads(saved)['format'],'dekvoro-backup')
        legacy=json.loads(saved);legacy['format']='ystreem-deck-backup'
        (self.tmp/'backups'/(ident+'.json')).write_text(json.dumps(legacy))
        code,raw=self.call('/api/action',self.token,{'type':'backup_restore','id':ident});self.assertEqual(code,200,raw)
        restored=json.loads(raw)['layout'];self.assertEqual(restored['profiles'][0]['name'],'Gaming');self.assertNotIn('token',restored['settings'])
        self.assertEqual(deck.load_config()['apps']['private']['path'],'C:/private/path.exe')
        self.assertEqual(self.call('/api/action',self.token,{'type':'backup_restore','id':'../pair'})[0],400)

    def test_custom_icon_read_upload(self):
        import base64
        png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2ioAAAAASUVORK5CYII='
        code,raw=self.call('/api/action',self.token,{'type':'custom_icon_upload','png':png});self.assertEqual(code,200,raw);ident=json.loads(raw)['id']
        code,raw=self.call('/api/action',self.token,{'type':'custom_icon_read','ids':[ident,'../pair']});self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)['icons'],{ident:png})
        self.assertEqual(self.call('/api/action',self.token,{'type':'custom_icon_upload','png':'bad'})[0],400)

    def test_extra_endpoints_authentication_and_limits(self):
        self.assertEqual(self.call('/api/action',None,{'type':'backup_list'})[0],401)
        self.assertEqual(self.call('/api/action',self.token,{'type':'app_icons','ids':['a']*25})[0],400)
        self.assertEqual(self.call('/api/action',self.token,{'type':'open_local_folder','name':'../'})[0],400)

    def test_discord_diagnostic_read_only(self):
        with patch.object(deck,'discord_worker',return_value={'ok':True,'report':{'windows':1,'controls':{}}}) as worker,patch.object(deck,'hotkey') as key:
            code,data=self.call('/api/action',self.token,{'type':'discord_diagnose'})
            self.assertEqual(code,200);self.assertEqual(json.loads(data)['report']['windows'],1)
            worker.assert_called_once_with('diagnose');key.assert_not_called()
            self.assertEqual(self.call('/api/action',None,{'type':'discord_diagnose'})[0],401)

class WebUITests(unittest.TestCase):
    def test_custom_controls(self):
        html=(pathlib.Path(__file__).resolve().parents[1]/'web'/'index.html').read_text(encoding='utf-8')
        self.assertNotIn('<select',html)
        self.assertNotIn('<option',html)
        self.assertIn('-webkit-tap-highlight-color:transparent',html)
        self.assertIn('function createPicker(',html)
        for ident in ('tileIcon','tileType','tileApp','tileWide','discordMode','mediaMode','wallpaper'):
            self.assertIn("createPicker('"+ident+"'",html)

    def test_unique_ids_and_media_buttons(self):
        # SVG symbols and interactive controls must never share IDs:
        # querySelector returns the first match, even if it is a symbol.
        class IDs(HTMLParser):
            def __init__(self):
                super().__init__()
                self.elements={}
            def handle_starttag(self,tag,attrs):
                ident=dict(attrs).get('id')
                if ident:self.elements.setdefault(ident,[]).append(tag)
        parser=IDs()
        parser.feed((pathlib.Path(__file__).resolve().parents[1]/'web'/'index.html').read_text(encoding='utf-8'))
        self.assertEqual({k:v for k,v in parser.elements.items() if len(v)>1},{})
        for action,button in [('prev','mediaPrev'),('play','mediaPlay'),('next','mediaNext')]:
            self.assertEqual(parser.elements[action],['symbol'])
            self.assertEqual(parser.elements[button],['button'])


class DiscordAccessibilityTests(unittest.TestCase):
    def setUp(self):
        import discord_controls as dc
        self.dc=dc
    def c(self,action,label,x=0,y=0,window=1,enabled=True,offscreen=False):
        return self.dc.Candidate(action,label,window,(x,y,24,24),enabled,offscreen,('invoke',))
    def test_labels_and_shortcut_suffix(self):
        self.assertEqual(self.dc.classify('Mute (Ctrl + Alt + Shift + F9)'),('Microphone','mute'))
        self.assertEqual(self.dc.classify('Undeafen, CTRL+SHIFT+D'),('Deafen','undeafen'))
        self.assertEqual(self.dc.classify('Mute Josh'),(None,None))
        self.assertEqual(self.dc.classify('Mute (Josh)'),(None,None))
        self.assertEqual(self.dc.classify('Share your screen'),('Screen sharing','share your screen'))
    def test_self_voice_strip_uses_neighbor(self):
        own=self.c('Microphone','mute',100,100);other=self.c('Microphone','mute',900,100)
        peer=self.c('Deafen','deafen',140,100)
        self.assertIs(self.dc.choose([other,own,peer],'Microphone')[0],own)
    def test_ambiguous_and_hidden_are_not_invoked(self):
        a=self.c('Microphone','mute',100,100);b=self.c('Microphone','mute',150,100)
        peer=self.c('Deafen','deafen',175,100)
        self.assertEqual(self.dc.choose([a,b,peer],'Microphone'),(None,'ambiguous'))
        self.assertEqual(self.dc.choose([a],'Microphone'),(None,'no_voice_pair'))
        self.assertEqual(self.dc.choose([self.c('Microphone','mute microphone',offscreen=True)],'Microphone'),(None,'not_exposed'))
    def test_alternative_pattern_and_no_retry_after_action(self):
        dc=self.dc
        from types import SimpleNamespace
        lib=SimpleNamespace(IUIAutomationTogglePattern='toggle',IUIAutomationInvokePattern='invoke',IUIAutomationLegacyIAccessiblePattern='legacy')
        el=Mock();legacy=Mock();raw=Mock();raw.QueryInterface.return_value=legacy
        el.GetCurrentPattern.side_effect=[None,None,raw]
        c=self.c('Microphone','mute microphone');c.element=el
        self.assertEqual(dc.invoke_once(c,lib),{'ok':True,'method':'legacy'})
        legacy.DoDefaultAction.assert_called_once()
        el.reset_mock(side_effect=True);toggle=Mock();toggle.Toggle.side_effect=RuntimeError('uncertain outcome');raw.QueryInterface.return_value=toggle;el.GetCurrentPattern.return_value=raw
        self.assertFalse(dc.invoke_once(c,lib)['ok']);el.GetCurrentPattern.assert_called_once_with(10015)
    def test_state_labels_and_unknown(self):
        dc=self.dc
        mic=self.c('Microphone','unmute',0,0,enabled=False)
        deaf=self.c('Deafen','undeafen',40,0)
        self.assertEqual(dc.voice_state([mic,deaf],None),{'muted':True,'deafened':True})
        self.assertIsNone(dc.candidate_state(self.c('Microphone','toggle microphone'),None))
        self.assertIsNone(dc.candidate_state(self.c('Microphone','unmute',offscreen=True),None))
    def test_live_cache_and_no_repeat(self):
        from dataclasses import replace
        dc=self.dc
        mic=self.c('Microphone','mute');deaf=self.c('Deafen','deafen',40)
        labels={'Microphone':'mute','Deafen':'deafen'}
        capture=Mock(return_value=([mic,deaf],{'windows':1,'buttons_scanned':2},None))
        session=dc.DiscordSession(capture,lambda c:replace(c,label=labels[c.action]))
        self.assertEqual(session.request('state')['voice_state'],{'muted':False,'deafened':False})
        def invoke(c,_):
            labels[c.action]='unmute';return {'ok':True,'method':'invoke'}
        with patch.object(dc,'invoke_once',side_effect=invoke) as call:
            self.assertTrue(session.request('Microphone')['voice_state']['muted'])
            labels['Deafen']='undeafen'
            self.assertTrue(session.request('state')['voice_state']['deafened'])
            call.assert_called_once()
        capture.assert_called_once()
    def test_replaced_control_rescans(self):
        dc=self.dc;mic=self.c('Microphone','mute');deaf=self.c('Deafen','deafen',40)
        new=self.c('Microphone','unmute')
        capture=Mock(side_effect=[([mic,deaf],{'windows':1,'buttons_scanned':2},None),([new,deaf],{'windows':1,'buttons_scanned':2},None)])
        session=dc.DiscordSession(capture,lambda c:None if c is mic else c)
        self.assertFalse(session.request('state')['voice_state']['muted'])
        self.assertTrue(session.request('state')['voice_state']['muted'])
        self.assertEqual(capture.call_count,2)
    def test_diagnostic_does_not_invoke(self):
        with patch.object(self.dc,'capture',return_value=([self.c('Microphone','mute microphone')],{'windows':1,'buttons_scanned':1},None)),patch.object(self.dc,'invoke_once') as invoke:
            report=self.dc.worker('diagnose');self.assertTrue(report['ok']);self.assertTrue(report['report']['controls']['Microphone']['ready']);invoke.assert_not_called()

class UnitTests(unittest.TestCase):
    def test_performance_rates(self):
        self.assertEqual(deck.extras.rates((10,20),(30,50),2),(10,15))
        self.assertEqual(deck.extras.rates((100,100),(0,50),1),(0,0))
        self.assertEqual(deck.extras.rates(None,(1,2),1),(None,None))


    def test_key_parse(self):
        self.assertEqual(deck.parse_hotkey('ctrl+shift+s'),[17,16,83])
        for v in ['', 'nope','CTRL+CTRL','CTRL+F99','A;B']:
            with self.assertRaises(ValueError):deck.parse_hotkey(v)
    def test_brand_data_directory_legacy_and_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            self.assertEqual(deck.data_directory(root),root/'Dekvoro')
            (root/'YstreemDeck').mkdir()
            self.assertEqual(deck.data_directory(root),root/'YstreemDeck')
            (root/'Dekvoro').mkdir()
            self.assertEqual(deck.data_directory(root),root/'Dekvoro')
            self.assertEqual(deck.PACKAGE,'com.ystreem.deck')
    def test_config(self):
        c=json.loads((deck.HERE/'config.example.json').read_text())
        self.assertEqual(c['port'],8767);self.assertIn('blender',c['apps'])
    def test_launch_allowlist(self):
        with patch.object(deck,'WIN',True):
            with self.assertRaises(ValueError):deck.launch_app('not-configured',{'apps':{}})
    def test_discord_not_configured(self):
        with self.assertRaises(ValueError):deck.handle_action({'type':'discord','id':'Disconnect'},{'discord':{}})
    def test_validation(self):
        for v in [None,[],{}, {'type':'media','id':'unknown'},{'type':'preference','name':'bad','value':True}]:
            with self.assertRaises(ValueError):deck.handle_action(v,{})

    def test_media_fallback(self):
        async def unavailable(*args):raise RuntimeError('No media session')
        with patch.object(deck,'media_request',unavailable), patch.object(deck,'hotkey') as key:
            self.assertEqual(deck.media_action('play'),'media_key')
            key.assert_called_once_with('MEDIA_PLAY_PAUSE')
    def test_media_session(self):
        async def available(*args):return None
        with patch.object(deck,'media_request',available),patch.object(deck,'hotkey') as key:
            self.assertEqual(deck.media_action('next'),'session')
            key.assert_not_called()

    def test_physical_key_mapping(self):
        mapping={0xa2:0x1d,0xa4:0x38,0xa0:0x2a,0x78:0x43}
        specs=deck.key_specs('CTRL+ALT+SHIFT+F9','scan',lambda k:mapping.get(k,0))
        self.assertEqual([x[1] for x in specs],[0x1d,0x38,0x2a,0x43])
        self.assertTrue(all(x[0]==0 and x[2]&8 for x in specs))
    def test_extended_media_key(self):
        spec=deck.key_specs('MEDIA_PLAY_PAUSE','scan',lambda k:0)[0]
        self.assertEqual(spec[:3],(0,0x22,9))
    def test_explicit_play_pause(self):
        import asyncio
        for status,called in [(4,'try_pause_async'),(5,'try_play_async')]:
            session=Mock()
            session.get_playback_info.return_value=Mock(playback_status=status)
            session.try_play_async=AsyncMock(return_value=True)
            session.try_pause_async=AsyncMock(return_value=True)
            session.try_toggle_play_pause_async=AsyncMock(return_value=True)
            with patch.object(deck,'current_session',AsyncMock(return_value=session)):
                asyncio.run(deck.media_request('play'))
                getattr(session,called).assert_awaited_once()
                session.try_toggle_play_pause_async.assert_not_called()
    def test_toggle_fallback(self):
        import asyncio
        session=Mock()
        session.get_playback_info.return_value=Mock(playback_status=4)
        session.try_pause_async=AsyncMock(return_value=False)
        session.try_toggle_play_pause_async=AsyncMock(return_value=True)
        with patch.object(deck,'current_session',AsyncMock(return_value=session)):
            asyncio.run(deck.media_request('play'))
        session.try_toggle_play_pause_async.assert_awaited_once()

    def test_start_menu_discovery(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);(root/'Games').mkdir()
            (root/'Games'/'Epic Games Launcher.lnk').write_text('mock shortcut')
            (root/'Uninstall.lnk').write_text('mock shortcut')
            found=deck.discover_installed_apps([root])
            self.assertEqual(len(found),1)
            key,app=next(iter(found.items()))
            self.assertTrue(key.startswith('start_'));self.assertEqual(app['name'],'Epic Games Launcher')
    def test_discovered_shortcut_launch(self):
        with tempfile.TemporaryDirectory() as d:
            link=pathlib.Path(d)/'Epic Games Launcher.lnk';link.touch()
            with patch.object(deck,'WIN',True),patch.object(deck,'app_catalog',return_value={'start_test':{'name':'Epic Games Launcher','shortcut':str(link)}}),patch.object(deck.os,'startfile',create=True) as start:
                deck.launch_app('start_test',{})
                start.assert_called_once_with(str(link))

    def test_closed_socket_response(self):
        handler=object.__new__(deck.Handler)
        handler.send_response=Mock()
        handler.send_header=Mock()
        handler.end_headers=Mock()
        handler.wfile=Mock()
        handler.wfile.write.side_effect=ConnectionAbortedError('USB disconnected')
        handler.send_bytes(200,b'{}')
        self.assertTrue(handler.close_connection)
    def test_discord_bridge_reuses_real_process(self):
        # Mock provider, real line protocol and real persistent child process.
        with tempfile.TemporaryDirectory() as tmp:
            script=pathlib.Path(tmp)/'discord_controls.py'
            script.write_text("import sys,json\nmuted=False\nfor line in sys.stdin:\n a=json.loads(line)['action']\n if a=='Microphone':muted=not muted\n print(json.dumps({'ok':True,'voice_state':{'muted':muted,'deafened':False}}),flush=True)\n",encoding='utf-8')
            old_voice=deck.STATE['discord_voice']
            try:
                with patch.object(deck,'HERE',pathlib.Path(tmp)),patch.object(deck,'WIN',True):
                    first=deck.discord_worker('state');child=deck.DISCORD_BRIDGE
                    action=deck.discord_worker('Microphone');after=deck.discord_worker('state')
                    self.assertIs(deck.DISCORD_BRIDGE,child)
                    self.assertFalse(first['discord_voice']['muted'])
                    self.assertTrue(action['discord_voice']['muted'])
                    self.assertTrue(after['discord_voice']['muted'])
                    self.assertLess(first['discord_voice']['revision'],action['discord_voice']['revision'])
                    self.assertLess(action['discord_voice']['revision'],after['discord_voice']['revision'])
            finally:
                with deck.DISCORD_BRIDGE_LOCK:deck.close_discord_bridge()
                with deck.LOCK:deck.STATE['discord_voice']=old_voice
    def test_direct_timeout_cooldown(self):
        import subprocess
        with patch.object(deck,'WIN',True),patch.object(deck,'DISCORD_DIRECT_COOLDOWN',0),patch.object(deck,'discord_worker',side_effect=subprocess.TimeoutExpired('test',3.5)) as run:
            with self.assertRaisesRegex(RuntimeError,'did not respond'):deck.discord_direct('Microphone')
            with self.assertRaisesRegex(RuntimeError,'timed out recently'):deck.discord_direct('Microphone')
            self.assertEqual(run.call_count,1)
            run.assert_called_once_with('Microphone')
    def test_verified_playback_change(self):
        import asyncio
        session=Mock()
        session.get_playback_info.return_value=Mock(playback_status=4)
        async def pause():
            session.get_playback_info.return_value=Mock(playback_status=5);return True
        session.try_pause_async=pause
        session.source_app_user_model_id='Brave'
        with patch.object(deck,'current_session',AsyncMock(return_value=session)):
            result=asyncio.run(deck.verified_media_toggle())
        self.assertTrue(result['confirmed']);self.assertFalse(result['desired'])
    def test_no_false_media_confirmation(self):
        import asyncio
        session=Mock()
        session.get_playback_info.return_value=Mock(playback_status=4)
        session.try_pause_async=AsyncMock(return_value=True)
        session.source_app_user_model_id='Brave'
        with patch.object(deck,'WIN',False),patch.object(deck,'current_session',AsyncMock(return_value=session)),patch.object(deck,'wait_playback',AsyncMock(return_value=False)):
            result=asyncio.run(deck.verified_media_toggle())
        self.assertFalse(result['confirmed'])
    def test_idempotent_window_fallback(self):
        import asyncio
        session=Mock()
        session.get_playback_info.return_value=Mock(playback_status=4)
        session.try_pause_async=AsyncMock(return_value=True)
        session.source_app_user_model_id='Brave'
        with patch.object(deck,'WIN',True),patch.object(deck,'current_session',AsyncMock(return_value=session)),patch.object(deck,'wait_playback',AsyncMock(side_effect=[False,True])),patch.object(deck,'media_app_command') as command:
            result=asyncio.run(deck.verified_media_toggle())
            command.assert_called_once_with('pause','Brave')
        self.assertTrue(result['confirmed']);self.assertTrue(result['fallback'])

if __name__=='__main__':unittest.main()
