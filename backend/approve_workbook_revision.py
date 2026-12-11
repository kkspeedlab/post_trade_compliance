"""Approve a workbook revision only if all parsed original orders are unchanged."""
import argparse, hashlib, sqlite3, json
from pathlib import Path
from datetime import datetime
from incremental import encode, digest
from post_trade_reconcile import read_orders
from execution_lock import execution_lock

def main():
    p=argparse.ArgumentParser()
    p.add_argument('workbook',type=Path)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    path=a.workbook
    name=path.name.casefold()
    dbpath=Path(__file__).resolve().parents[1]/'private'/'reconciliation.sqlite3'
    if not dbpath.is_file(): raise SystemExit('Database missing')
    with execution_lock():
        with sqlite3.connect(dbpath) as db:
            old=db.execute('SELECT fingerprint FROM workbook_register WHERE name=?',(name,)).fetchone()
            if not old: raise SystemExit('Workbook not registered')
            fp=hashlib.sha256(path.read_bytes()).hexdigest()
            current={}
            for o in read_orders(path):
                oid=digest([name,o['account'],o['source_row']])[:24]
                o['order_id']=oid
                if oid in current: raise SystemExit('Duplicate order ID')
                current[oid]=o
            prior={}
            for oid,payload in db.execute('SELECT id,payload FROM original_orders'):
                o=json.loads(payload)
                if o['source'].casefold()==name: prior[oid]=o
            if not current or encode(current)!=encode(prior):
                raise SystemExit('HOLD: original order fields differ; no change made')
            if hashlib.sha256(path.read_bytes()).hexdigest()!=fp:
                raise SystemExit('Workbook changed during verification')
            print('VERIFIED:',len(current),'identical original orders')
            if old[0]==fp:
                print('Fingerprint already current');return
            if not a.apply:
                print('DRY RUN: no changes');return
            backup=dbpath.with_name('reconciliation_before_revision_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
            with sqlite3.connect(backup) as dest: db.backup(dest)
            db.execute('CREATE TABLE IF NOT EXISTS workbook_revision_audit (name TEXT, old_hash TEXT, new_hash TEXT, approved_at TEXT)')
            db.execute('INSERT INTO workbook_revision_audit VALUES (?,?,?,?)',(name,old[0],fp,datetime.now().isoformat()))
            db.execute('UPDATE workbook_register SET fingerprint=? WHERE name=?',(fp,name))
            db.commit()
            print('APPROVED; backup:',backup)
if __name__=='__main__': main()
