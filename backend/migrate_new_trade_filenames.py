"""Rename only the seven historical reports published in the selected run."""
import argparse
import hashlib
import shutil
import sqlite3
from pathlib import Path
from datetime import datetime
from pypdf import PdfReader
from execution_lock import execution_lock

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-date',required=True)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    stamp=datetime.strptime(a.run_date,'%Y-%m-%d').strftime('%Y_%m_%d')
    db=Path('private/reconciliation.sqlite3')
    if not db.is_file(): raise SystemExit('Database missing')
    expected={(d,ac) for d,accounts in [('2026-11-02',('ADV','ELE','ENV')),('2026-11-05',('ADV','ELE','ENV','JOINT'))] for ac in accounts}
    with execution_lock(), sqlite3.connect(db) as c:
        plan=[]
        for day,account in sorted(expected):
            rows=c.execute('SELECT pdf FROM report_register WHERE day=? AND account=?',(day,account)).fetchall()
            if len(rows)!=1: raise SystemExit(f'Expected exactly one registered report: {day} {account}')
            old=Path(rows[0][0])
            new=old.with_name(f"{account}_Trade_Reconciliation_{day.replace('-', '_')}.pdf")
            if old==new and old.is_file():
                print('Already renamed',old.name)
                continue
            if not old.name.startswith(f'{account}_Trade_Reconciliation_{stamp}_') or not old.is_file() or new.exists():
                raise SystemExit(f'Unexpected source or target conflict: {old} -> {new}')
            first=PdfReader(str(old)).pages[0].extract_text() or ''
            if f'Order date: {day}' not in first or f'Trade Reconciliation — {account}' not in first:
                raise SystemExit(f'PDF identity verification failed: {old}')
            plan.append((day,account,old,new,sha(old)))
            print(old.name,'->',new.name)
        if not a.apply:
            print('DRY RUN:',len(plan),'renames; no changes')
            return
        if not plan: return
        backup=db.with_name('reconciliation_before_rename_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
        with sqlite3.connect(backup) as b: c.backup(b)
        created=[]
        try:
            for day,account,old,new,h in plan:
                with new.open('xb') as dst:
                    created.append(new)
                    with old.open('rb') as src: shutil.copyfileobj(src,dst)
                if sha(new)!=h or sha(old)!=h: raise RuntimeError('Content verification failed')
            with c:
                for day,account,old,new,h in plan:
                    cur=c.execute('UPDATE report_register SET pdf=? WHERE day=? AND account=? AND pdf=?',(str(new),day,account,str(old)))
                    if cur.rowcount!=1: raise RuntimeError('Register changed')
        except Exception:
            for path in created: path.unlink(missing_ok=True)
            raise
        for day,account,old,new,h in plan:
            if sha(old)!=h or sha(new)!=h: raise RuntimeError('File changed; original retained')
            old.unlink()
        print('SUCCESS:',len(plan),'PDFs renamed; contents unchanged. Backup:',backup)

if __name__=='__main__': main()
