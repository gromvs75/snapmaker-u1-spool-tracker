"""Replay a supplied diagnostic DB copy offline; never open an installed profile."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--database',type=Path,required=True)
    p.add_argument('--filename',required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.source.resolve()/'src'))
    from tracker_uid_catalog import UidCatalog
    from tracker_uid_accounting import TrackerUidService
    from tracker_uid_motion_adapter import UidMotionAdapter
    with tempfile.TemporaryDirectory(prefix='tracker-cancel-replay-') as folder:
        db=Path(folder)/'tracker.sqlite';shutil.copy2(args.database,db)
        catalog=UidCatalog(db)
        try:
            row=catalog.db.execute('SELECT * FROM uid_motion_captures WHERE filename=? ORDER BY observed DESC LIMIT 1',(args.filename,)).fetchone()
            assert row and row['history'] and row['evidence']
            pid=row['printer_id'];history=json.loads(row['history']);evidence=json.loads(row['evidence'])
            class Fleet:
                def snapshot(self):return {pid:dict(printer_id=pid,state='module_missing',printer_connected=True,
                    channels={str(i):dict(state='unknown',uid=None) for i in range(4)})}
            service=TrackerUidService(Fleet(),catalog);adapter=UidMotionAdapter(service)
            from tracker_uid_history_review import HistoryReview
            proposal=HistoryReview(service.accounting).detail(row['key']).get('usage_proposal')
            before={r['spool_id']:r['remaining_mg'] for r in catalog.db.execute('SELECT * FROM uid_spools')}
            first=adapter.finish(pid,history,evidence,bound_key=row['key'])
            second=adapter.finish(pid,history,evidence,bound_key=row['key'])
            after={r['spool_id']:r['remaining_mg'] for r in catalog.db.execute('SELECT * FROM uid_spools')}
            result=dict(first=first,second=second,history_mm=history['filament_used'],
                live_mm=evidence['comparison']['printer_total_mm'],
                heads=[dict(head=h['head'],net_mm=h['net_mm']) for h in evidence['heads']],
                debit_by_head={r['channel']:before[r['spool_id']]-after[r['spool_id']]
                    for r in catalog.db.execute('SELECT * FROM uid_job_tools WHERE job_key=?',(row['key'],))},
                job_state=service.accounting.job(row['key'])['state'],source=str(args.source.resolve()),
                proposal_before=proposal and {k:proposal[k] for k in ('basis','totals_mg')},
                offline=True,installed_profile_modified=False)
        finally:catalog.close()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
