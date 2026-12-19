"""Read-only diagnostics for Windows media sessions; no account credentials or track titles."""
import asyncio
import sys

async def report():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager=await asyncio.wait_for(Manager.request_async(),timeout=3)
    current=manager.get_current_session()
    sessions=list(manager.get_sessions())
    print('Windows media session count:',len(sessions))
    for i,session in enumerate(sessions,1):
        info=session.get_playback_info()
        controls=info.controls if info else None
        print(f'Session {i}: source={session.source_app_user_model_id}')
        print('  Current:',bool(current and current.source_app_user_model_id==session.source_app_user_model_id))
        print('  Playback status:',getattr(info,'playback_status',None))
        for attr in ('is_play_enabled','is_pause_enabled','is_play_pause_toggle_enabled','is_next_enabled','is_previous_enabled'):
            print(' ',attr,':',getattr(controls,attr,None))
    if not sessions:print('Start playback in your browser and run this test again.')
    print('No playback commands were sent.')

if __name__=='__main__':
    print('Python:',sys.version.split()[0])
    try:asyncio.run(asyncio.wait_for(report(),timeout=6))
    except Exception as exc:print('Windows media diagnostic failed:',type(exc).__name__,str(exc)[:180])
