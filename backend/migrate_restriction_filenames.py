"""Rename registered restriction PDFs without changing their contents."""
import argparse
import hashlib
import re
import sqlite3
import shutil
from datetime import datetime, date
from pathlib import Path
from pypdf import PdfReader
from execution_lock import execution_lock

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'private'/'investment_restrictions.sqlite3'

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    with execution_lock():
        if not DB.is_file(): raise RuntimeError('Database missing')
        with sqlite3.connect(DB) as db:
            plan=[]
            for day,account,pdf in db.execute('SELECT day,account,pdf FROM reports ORDER BY day,account'):
                old=Path(pdf)
                d=date.fromisoformat(day)
                if account not in ('ADV','ELE','ENV','JOINT','COMPANY') or old.parent.name!=account or old.parent.parent.name!='Investment Restrictions':
                    raise RuntimeError('Unexpected registered path: '+str(old))
                new=old.with_name(f'{account}_Investment_Restrictions_{d:%Y_%m_%d}.pdf')
                if not old.is_file(): raise RuntimeError('Missing PDF: '+str(old))
                content=' '.join(page.extract_text() or '' for page in PdfReader(old).pages)
                if not re.search(re.escape(account)+r'\s*\|\s*Valuation date:\s*'+re.escape(day)+r'\b',content):
                    raise RuntimeError('PDF identity mismatch: '+str(old))
                if old==new: continue
                if new.exists(): raise RuntimeError('Destination already exists: '+str(new))
                plan.append((day,account,old,new,digest(old)))
            print('Registered PDFs to migrate:',len(plan))
            for day,account,old,new,h in plan: print(old.name,'->',new.name)
            if not a.apply or not plan: return
            backup=DB.with_name('investment_restrictions_before_rename_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
            with sqlite3.connect(backup) as b: db.backup(b)
            print('Database backup:',backup)
            created=[]
            try:
                for day,account,old,new,h in plan:
                    with new.open('xb') as f:
                        created.append(new)
                        with old.open('rb') as src: shutil.copyfileobj(src,f)
                    if digest(new)!=h: raise RuntimeError('Copy verification failed: '+str(new))
                with db:
                    for day,account,old,new,h in plan:
                        cur=db.execute('UPDATE reports SET pdf=? WHERE day=? AND account=? AND pdf=?',(str(new),day,account,str(old)))
                        if cur.rowcount!=1: raise RuntimeError('Register changed')
            except Exception:
                for new in created: new.unlink()
                raise
            for day,account,old,new,h in plan:
                if digest(old)!=h or digest(new)!=h: raise RuntimeError('File changed; originals retained where possible')
                old.unlink()
            print('SUCCESS: migrated and verified',len(plan),'PDFs; contents unchanged')

if __name__=='__main__': main()
