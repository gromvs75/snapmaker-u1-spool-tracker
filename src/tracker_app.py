"""Stable desktop entrypoint. Existing 2.1 data; explicit connections only."""
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import sys
import threading

VERSION = '2.2.5'


def data_directory():
    override = os.environ.get('TRACKER20_DATA_DIR')
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    elif sys.platform == 'win32':
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData' / 'Local')))
    else:
        base = Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local' / 'share')))
    return base / 'Snapmaker Tracker 2.1'


def build_info():
    path = Path(__file__).with_name('tracker_build.json')
    info = json.loads(path.read_text()) if path.exists() else {'source_sha256':'unpackaged','built_at':None}
    return dict(info, version=VERSION, mode='user', isolation='Подключения запускаются только по вашей команде.')


def main(argv=None):
    # Never silently ignore --data/--allow-url intended for the lab launcher.
    arguments=sys.argv[1:] if argv is None else argv
    if arguments:
        if len(arguments)!=1 or arguments[0].startswith('-'):return 2
        from tracker_user_hook import handle_slicer_hook
        return handle_slicer_hook(data_directory(),arguments[0],output_name=os.environ.get('SLIC3R_PP_OUTPUT_NAME'))
    # Isolated acceptance runs exercise the packaged workers/HTTP routes without
    # creating a native window, tray icon or taking the user's desktop focus.
    headless = os.environ.get('TRACKER_BENCH_HEADLESS') == '1'
    if headless and not os.environ.get('TRACKER20_DATA_DIR'):return 2
    from tracker_uid_session import Session
    from tracker_uid_catalog import CatalogBusyError
    from tracker_uid_collectors import create_workers, ReadOnlyMoonraker
    from tracker_uid_sender import Sender
    from tracker_uid_gui import serve
    from tracker_uid_window import UidWindow
    directory = data_directory()
    try:
        session = Session(directory, worker_factory=create_workers, rfid_auto_sync=True)
    except CatalogBusyError:
        # Expected rejection must not open a PyInstaller exception dialog.
        try:
            if headless:return 2
            from tracker_user_hook import instance_call
            instance_call(directory,'window',{'action':'show'})
        except (ValueError,OSError,KeyError):pass
        return 2
    directory.joinpath('logs').mkdir(exist_ok=True)
    handler = RotatingFileHandler(directory/'logs'/'tracker.log', maxBytes=2_000_000, backupCount=5, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(threadName)s %(message)s'))
    logger = logging.getLogger('tracker20'); logger.setLevel(logging.INFO); logger.addHandler(handler)
    info = build_info()
    logger.info('START version=%s source=%s data=%s connections=stopped',
                info['version'], info.get('source_sha256', 'unverified'), directory)
    sender = Sender(session, lambda: [session.call('settings')['values'].get('spoolman_url','')])
    from tracker_uid_forecast import SliceForecast
    import tempfile
    isolated = bool(os.environ.get('TRACKER20_DATA_DIR'))
    orca = None
    if sys.platform == 'darwin' and not isolated:
        from tracker_macos_orca import MacOrcaDialog
        from tracker_orca_preprint import OrcaPreprint
        orca = OrcaPreprint(MacOrcaDialog())
    forecast = SliceForecast(session, directory/'slices' if isolated else Path(tempfile.gettempdir())/'snapmaker_orca_model',
                             orca=orca)
    server = thread = shell = reminders = None
    previous_signals = {}
    shutdown = threading.Event()
    descriptor=directory/'instance.json'
    try:
        def status_reader(pid):
            printer = next(p for p in session.call('settings')['values']['printers'] if p['id']==pid)
            if not session.connected:
                raise ValueError('Подключения остановлены.')
            return ReadOnlyMoonraker(printer['url']).status()['print_stats']['state']
        from tracker_desktop_files import BackupFiles
        backup_files=None
        if not headless:
            import webview
            backup_files=BackupFiles(lambda: shell._window if shell else None,webview,
                                     on_dialog_closed=lambda: shell.show() if shell else None)
        forecast.start()
        server = serve(session,session.fleet,status_reader=status_reader,sender=sender,app_info=info,forecast=forecast,
                       window_action=lambda action:getattr(shell,action)() if shell else None,backup_file=backup_files)
        thread = threading.Thread(target=server.serve_forever,name='tracker20-http'); thread.start()
        url = f'http://127.0.0.1:{server.server_port}'
        logger.info('GUI %s', url)
        if not headless:
            shell = UidWindow(url,directory/'webview',title=f'Snapmaker U1 Spool Tracker {VERSION}',tray_title=f'Tracker {VERSION}',forecast=forecast,
                              language_reader=lambda: session.call('settings')['values'].get('language', 'ru'))
        from tracker_print_end import PrintEndReminders
        def remind_print_end(event):
            if shell:shell.show_print_history()
            logger.info('Print-end reminder state=%s job=%s display=%s',
                        event['state'],event['key'],'headless' if headless else 'history')
        reminders=PrintEndReminders(lambda:session.call('print_end_state'),remind_print_end)
        reminders.start()
        # Per-profile IPC capability, never a public fixed-port write endpoint.
        from tracker_uid_migration import atomic
        atomic(descriptor,json.dumps(dict(port=server.server_port,token=server.tracker_token)).encode())
        descriptor.chmod(0o600)
        def stop(signum, frame):
            logger.info('Exit requested signal=%s', signum)
            if headless:shutdown.set()
            else:shell.quit()
        for signum in (signal.SIGTERM,signal.SIGINT):
            previous_signals[signum] = signal.getsignal(signum)
            if sys.platform=='darwin' and not headless:
                # Cocoa may stay inside its native run loop without executing
                # Python bytecode; ordinary Python signal callbacks then wait.
                from PyObjCTools import MachSignals
                MachSignals.signal(signum,lambda number: stop(number,None))
            else:
                signal.signal(signum,stop)
        if headless:
            while not shutdown.wait(.1):
                if (directory/'bench-stop').is_file():break
        else:shell.run()
    except BaseException:
        logger.exception('Application failed')
        raise
    finally:
        if reminders:reminders.stop()
        descriptor.unlink(missing_ok=True)
        for signum, previous in previous_signals.items(): signal.signal(signum,previous)
        if server:
            server.shutdown()
            if thread: thread.join()
            server.server_close()
        sender.stop()
        forecast.stop()
        session.close()
        logger.info('STOP clean shutdown')
        handler.close(); logger.removeHandler(handler)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
