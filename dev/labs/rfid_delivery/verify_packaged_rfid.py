"""Exercise the frozen Mac/Windows application with a loopback RFID printer.

No physical printer or user profile is used. Covers both native Snapmaker
metadata and OpenTag3D through the actual packaged WebSocket client/runtime.
"""
import argparse
import asyncio
import copy
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import tempfile
import threading
import time
from urllib.request import build_opener, ProxyHandler, Request

from aiohttp import web

ORIGINAL = 'A1B2C3D4'
OTHER = '04AABBCCDDEEFF'


def wait(fn, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(.15)
    raise TimeoutError('Packaged RFID acceptance timed out')


def run(executable, output):
    output.mkdir(parents=True, exist_ok=True)
    controls = {'metadata': False}
    calls = []
    native = dict(OFFICIAL=True, CARD_UID=[161,178,195,212], VENDOR='Snapmaker',
        MANUFACTURER='Sunlu', MAIN_TYPE='PLA', SUB_TYPE='SnapSpeed', COLOR_NUMS=1,
        RGB_1=15150877, ALPHA=255, DIAMETER=175, WEIGHT=500)
    tag = dict(schema=1, format='opentag', uid=OTHER, identity='opentag:chip:'+OTHER,
        manufacturer='eSUN', material='PETG', name='PETG Basic', material_id='opentag:PETG',
        variant_id='Basic', colors=['808080'], color='808080', alpha=255,
        diameter_mm=1.75, nominal_weight_g=1000, nozzle_min_c=240, nozzle_max_c=260, bed_c=70)
    reader = dict(schema_version=1, epoch='synthetic-boot', sequence=1, state='ready',
        channels={str(i):dict(state='absent',uid=None) for i in range(4)})
    reader['channels']['1'] = dict(state='present',uid=OTHER,sequence=1,age_seconds=0,tag=tag)
    reader['channels']['3'] = dict(state='present',uid=ORIGINAL,sequence=1,age_seconds=0)
    def snapshot():
        status = dict(print_stats=dict(state='standby',filename='',filament_used=0),
            webhooks=dict(state='ready'), toolhead=dict(extruder='extruder'), tracker_uid=copy.deepcopy(reader),
            print_task_config=dict(auto_replenish_filament=False,extruder_map_table=list(range(4)),extruders_replenished=list(range(4))),
            filament_detect=dict(state=[0]*4,info=[{}, {}, {}, native if controls['metadata'] else {}]))
        for ch,side in ((1,'left'),(3,'right')):
            status['filament_feed '+side] = {'extruder'+str(ch):dict(module_exist=True,
                filament_detected=True,channel_error='ok',channel_state='preload_finish')}
        return status
    async def handler(request):
        if request.path in ('/websocket','/klippysocket'):
            ws=web.WebSocketResponse(); await ws.prepare(request)
            async for message in ws:
                q=message.json(); method=q['method']; calls.append(q)
                if method=='printer.objects.list': result={'objects':list(snapshot())}
                elif method in ('printer.objects.query','printer.objects.subscribe'):
                    result={'status':snapshot(),'eventtime':time.monotonic()}
                elif method=='motion_report/dump_trapq':
                    result={'header':['time','duration','velocity','acceleration','position','direction']}
                else:
                    await ws.send_json(dict(id=q['id'],error={'code':-32601,'message':'Unsupported in read-only fixture'}))
                    continue
                await ws.send_json(dict(id=q['id'],result=result))
            return ws
        if request.method!='GET': return web.Response(status=405)
        if request.path=='/printer/objects/list': result={'objects':list(snapshot())}
        elif request.path=='/printer/objects/query': result={'status':snapshot()}
        elif request.path=='/server/history/list': result={'jobs':[],'count':0}
        else: return web.Response(status=404)
        return web.json_response({'result':result})
    started=queue.Queue(); shutdown=threading.Event()
    async def server():
        app=web.Application();app.router.add_route('*','/{tail:.*}',handler)
        runner=web.AppRunner(app);await runner.setup()
        site=web.TCPSite(runner,'127.0.0.1',0);await site.start()
        started.put(site._server.sockets[0].getsockname()[1])
        while not shutdown.is_set():await asyncio.sleep(.1)
        await runner.cleanup()
    thread=threading.Thread(target=lambda:asyncio.run(server()),daemon=True);thread.start()
    port=started.get(timeout=10); client=build_opener(ProxyHandler({})); proc=None
    try:
        with tempfile.TemporaryDirectory(prefix='tracker-frozen-rfid-') as name, (output/'console.log').open('wb') as log:
            profile=Path(name); descriptor={}
            env=dict(os.environ,TRACKER20_DATA_DIR=str(profile),TRACKER_BENCH_HEADLESS='1')
            for key in ('PYTHONPATH','PYTHONHOME'):env.pop(key,None)
            def api(path, body=None):
                req=Request('http://127.0.0.1:'+str(descriptor['port'])+'/api/'+path,
                    data=None if body is None else json.dumps(body).encode(),
                    headers={'Content-Type':'application/json','X-Tracker-Token':descriptor['token']})
                with client.open(req,timeout=10) as response:return json.load(response)
            def launch():
                nonlocal proc,descriptor
                (profile/'bench-stop').unlink(missing_ok=True)
                proc=subprocess.Popen([str(executable.resolve())],env=env,cwd=profile,stdout=log,stderr=log)
                def ready():
                    if proc.poll() is not None:raise RuntimeError('Frozen application exited')
                    return (profile/'instance.json').exists()
                wait(ready);descriptor=json.loads((profile/'instance.json').read_text())
            def stop():
                (profile/'bench-stop').write_text('stop\n')
                assert proc.wait(20)==0
                assert not (profile/'instance.json').exists()
            def data():return api('desktop/data')
            def connect():api('connections_start',{'confirmed':True})
            launch()
            settings=api('state')['settings']
            api('settings',dict(values={'printers':[{'id':'synthetic','name':'Synthetic RFID','url':'http://127.0.0.1:'+str(port)}],
                'selected_printer':'synthetic'}, expected_revision=settings['revision']))
            connect()
            def initial():
                d=data()
                return d if len(d['discovered_spools'])==1 and len(d['spools'])==1 else None
            first=wait(initial)
            sid=first['discovered_spools'][0]['spool_id']
            assert first['discovered_spools'][0]['uid']==ORIGINAL
            controls['metadata']=True
            def complete():
                d=data()
                return d if len(d['spools'])==2 and not d['discovered_spools'] else None
            filled=wait(complete)
            original=filled['spools'][sid]
            assert original['name']=='Snapmaker PLA SnapSpeed' and original['remaining_g']==500
            assert original['color'].upper()=='#E72F1D'
            assert any(r.get('uid')==ORIGINAL and r['channel']=='3' and r['usable'] for r in filled['observations'])
            other=next(s for s in filled['spools'].values() if s.get('uid')==OTHER)
            assert other['remaining_g']==1000 and other['material']=='PETG'
            stop()
            # Only the disposable, stopped test profile is edited to model usage.
            with closing(sqlite3.connect(profile/'tracker.sqlite')) as db:
                with db:
                    db.execute('UPDATE uid_spools SET remaining_mg=321123 WHERE uid=?',(ORIGINAL,))
            launch();connect()
            def rebound():
                d=data()
                return d if any(r.get('uid')==ORIGINAL and r.get('usable') for r in d['observations']) else None
            again=wait(rebound)
            assert len(again['spools'])==2 and again['spools'][sid]['remaining_g']==321.123
            assert not again['discovered_spools']
            stop()
            assert any('filament_detect' in q.get('params',{}).get('objects',{}) for q in calls)
            assert not any(q['method']=='printer.gcode.script' for q in calls)
            report=dict(passed=True,frozen_executable=str(executable),platform=os.sys.platform,
                native_same_card_completed=True,initial_mass_g=500,original_assignment='T3',
                opentag_unchanged=True,restart_preserves_id_and_used_balance=True,
                balance_after_restart_g=321.123,card_count=2,physical_printer_used=False,
                printer_commands=False,native_window_test=False)
            (output/'results.json').write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report,indent=2))
    finally:
        if proc and proc.poll() is None:proc.terminate();proc.wait(20)
        shutdown.set();thread.join(timeout=10)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.exe,args.output)
