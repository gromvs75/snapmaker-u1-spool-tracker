import json
from pathlib import Path
import re
import threading
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import pytest
from tracker_app import data_directory, build_info, main
from tracker_uid_gui import serve
from tracker_uid_session import Session
from tracker_uid_sender import Sender


def test_user_data_separate_and_override(tmp_path, monkeypatch):
    monkeypatch.delenv('TRACKER20_DATA_DIR', raising=False)
    assert data_directory().name == 'Snapmaker Tracker 2.1'
    monkeypatch.setenv('TRACKER20_DATA_DIR', str(tmp_path))
    assert data_directory() == tmp_path
    manifest = json.loads((Path(__file__).resolve().parents[1] / 'SOURCE-MANIFEST.json').read_text())
    assert build_info()['version'] == manifest['version']
    assert main(['--data','ignored-lab-directory']) == 2
    assert not (tmp_path/'tracker.sqlite').exists()


def test_headless_bench_cannot_use_installed_profile(monkeypatch):
    monkeypatch.setenv('TRACKER_BENCH_HEADLESS','1')
    monkeypatch.delenv('TRACKER20_DATA_DIR',raising=False)
    assert main([])==2


def test_headless_bench_serves_without_creating_native_shell(tmp_path):
    import os,subprocess,sys,time
    from pathlib import Path
    source=str(Path(__file__).resolve().parents[1]/'src')
    code=f'''import sys
sys.path.insert(0,{source!r})
import tracker_uid_window
def forbidden(*args,**kwargs):
    raise AssertionError("Headless bench attempted to create a native window")
tracker_uid_window.UidWindow=forbidden
from tracker_app import main
raise SystemExit(main([]))
'''
    process=subprocess.Popen([sys.executable,'-c',code],env=dict(os.environ,
        TRACKER_BENCH_HEADLESS='1',TRACKER20_DATA_DIR=str(tmp_path/'isolated')),stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        descriptor=tmp_path/'isolated'/'instance.json';deadline=time.monotonic()+15
        while not descriptor.exists() and process.poll() is None and time.monotonic()<deadline:time.sleep(.05)
        assert descriptor.exists()
        data=json.loads(descriptor.read_text())
        request=Request(f'http://127.0.0.1:{data["port"]}/api/state',headers={'X-Tracker-Token':data['token']})
        with urlopen(request,timeout=5) as response:assert 'spools' in json.load(response)
        assert process.poll() is None
        process.terminate();stdout,stderr=process.communicate(timeout=15)
        if sys.platform == 'win32':
            # Popen.terminate uses TerminateProcess(..., 1), not SIGTERM.
            # It cannot run Python's shutdown handler. Native tray Exit is
            # checked separately against the packaged Windows application.
            assert process.returncode == 1, stderr.decode()
        else:
            assert process.returncode==0,stderr.decode()
            assert not descriptor.exists()
    finally:
        if process.poll() is None:process.kill();process.wait()


@pytest.mark.parametrize('allowed', [None, ['http://127.0.0.1:19871']])
def test_catalog_cannot_bypass_allowlist(tmp_path, monkeypatch, allowed):
    session = Session(tmp_path, allowed_urls=[])
    settings = session.call('settings')
    session.call('save_settings', values={'spoolman_url':'http://127.0.0.1:19872'}, expected_revision=settings['revision'])
    requests = []
    monkeypatch.setattr('tracker_uid_spoolman.Client', lambda url: requests.append(url))
    sender = Sender(session, allowed) if allowed else None
    server = serve(session, session.fleet, sender=sender)
    thread = threading.Thread(target=server.serve_forever); thread.start()
    try:
        url = f'http://127.0.0.1:{server.server_port}'
        with urlopen(url) as response: html = response.read().decode()
        token = json.loads(re.search(r'const TOKEN=("[^"]+")', html).group(1))
        with pytest.raises(HTTPError) as caught:
            urlopen(Request(url+'/api/refresh_catalog', data=b'{}', headers={'X-Tracker-Token':token,'Content-Type':'application/json'}))
        assert caught.value.code == 409
        assert 'не разрешён' in caught.value.read().decode()
        assert requests == []
        assert not session.connected
    finally:
        server.shutdown(); thread.join(); server.server_close(); session.close()


def test_sender_policy_tracks_explicit_settings_without_starting(tmp_path):
    session = Session(tmp_path)
    try:
        sender = Sender(session, lambda: [session.call('settings')['values'].get('spoolman_url','')])
        assert not sender.allowed_urls and sender._thread is None
        settings = session.call('settings')
        session.call('save_settings',values={'spoolman_url':'http://127.0.0.1:19872'},expected_revision=settings['revision'])
        assert sender.permits('http://127.0.0.1:19872/')
        assert not sender.permits('http://127.0.0.1:19873')
        assert not session.connected and sender._thread is None
    finally:
        session.close()
