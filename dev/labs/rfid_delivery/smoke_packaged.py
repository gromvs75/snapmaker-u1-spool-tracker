"""Exercise a packaged preview's HTTP shell with a fresh disposable profile."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from urllib.request import build_opener, ProxyHandler, Request


def run(executable, report, version='2.2.1-rfid-preview.7'):
    with tempfile.TemporaryDirectory(prefix='rfid-packaged-smoke-') as name:
        profile = Path(name)
        env = dict(os.environ, TRACKER20_DATA_DIR=str(profile), TRACKER_BENCH_HEADLESS='1')
        for key in ('PYTHONPATH', 'PYTHONHOME'):
            env.pop(key, None)
        with (profile/'console.log').open('wb') as log:
            process = subprocess.Popen([str(executable.resolve())], cwd=profile, env=env,
                                       stdout=log, stderr=subprocess.STDOUT)
            try:
                until = time.monotonic()+40
                while not (profile/'instance.json').exists():
                    if process.poll() is not None or time.monotonic() > until:
                        raise RuntimeError('Preview failed to start: '+(profile/'console.log').read_text())
                    time.sleep(.1)
                instance = json.loads((profile/'instance.json').read_text())
                url = 'http://127.0.0.1:'+str(instance['port'])
                client = build_opener(ProxyHandler({}))
                with client.open(url, timeout=5) as response:
                    html = response.read().decode()
                assert version in html
                assert 'desktopRefreshInventory' in html
                assert 'discovery_complete' in html
                with client.open(Request(url+'/api/desktop/data',
                    headers={'X-Tracker-Token':instance['token']}), timeout=5) as response:
                    data = json.load(response)
                assert data['connections']['connected'] is False
                result = dict(passed=True, frozen_executable=str(executable),
                    isolated_profile=True, connections_started=False,
                    native_window_opened=False, html_includes_rfid=True,
                    desktop_endpoint=True, hardware_test=False)
            finally:
                if process.poll() is None:
                    (profile/'bench-stop').write_text('stop\n')
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill(); process.wait()
                        raise RuntimeError('Preview required forced termination')
            assert process.returncode == 0, process.returncode
            assert not (profile/'instance.json').exists()
            result['clean_exit'] = True
            report.write_text(json.dumps(result, indent=2)+'\n')
            print(json.dumps(result, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--version', default='2.2.1-rfid-preview.7')
    args = parser.parse_args()
    run(args.exe, args.report, args.version)
