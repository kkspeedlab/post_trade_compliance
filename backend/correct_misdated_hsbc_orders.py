"""One-time audited correction of confirmed misdated HSBC instructions."""
import argparse, json, sqlite3
from pathlib import Path
from datetime import datetime
from execution_lock import execution_lock

BAD={'multistextemplate261130_establ.xlsx','multistextemplate261130_joint.xlsx'}
GOOD={'multistextemplate261201_establ.xlsx','multistextemplate261201_joint.xlsx'}
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--orders-root',type=Path,required=True)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    with execution_lock():
        if not a.orders_root.is_dir(): raise ValueError('Orders root missing')
        files={f.name.casefold() for f in a.orders_root.rglob('*.xlsx')}
        if BAD & files or not GOOD <= files: raise ValueError('Expected incorrect files absent and correct files present')
        dbpath=ROOT/'private/reconciliation.sqlite3'
        with sqlite3.connect(dbpath.as_uri()+'?mode=rw',uri=True) as db:
            db.execute('BEGIN IMMEDIATE')
            rows=[(oid,payload,json.loads(payload)) for oid,payload in db.execute('SELECT id,payload FROM original_orders')]
            bad=[(i,p,o) for i,p,o in rows if o['source'].casefold() in BAD]
            good=[o for i,p,o in rows if o['source'].casefold() in GOOD]
            if not bad:
                print('No incorrect orders remain');return
            if len(bad)!=12 or len(good)!=12 or any(o['bank']!='HSBC' or o['day']!='2026-11-30' for i,p,o in bad) or any(o['bank']!='HSBC' or o['day']!='2026-12-01' for o in good): raise ValueError('Unexpected order population; no changes made')
            from collections import Counter
            def signature(o): return (o['account'],o['key'],o['side'],o['quantity'])
            if Counter(signature(o) for i,p,o in bad)!=Counter(signature(o) for o in good): raise ValueError('Instructions differ; no changes made')
            from pypdf import PdfReader
            for account,pdf in db.execute("SELECT account,pdf FROM report_register WHERE day='2026-11-30'"):
                if account not in {'ADV','ELE','ENV'}: raise ValueError('Unexpected registered account: '+account)
                text=' '.join(page.extract_text() or '' for page in PdfReader(pdf).pages).casefold()
                if 'eq_upload_all_accts_20261130.xlsx' not in text or 'hsbc' in text or 'multistextemplate' in text or 'order date: 2026-11-30' not in text:
                    raise ValueError('Existing report requires manual review: '+pdf)
                print('PRESERVE verified UBS-only report:',pdf)
            for i,p,o in bad: print(i,o['account'],o['instrument'],o['quantity'])
            if not a.apply:
                print('PREVIEW: 12 incorrect orders identified; no changes made');return
            stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            backup=dbpath.with_name('reconciliation_before_correction_'+stamp+'.sqlite3')
            with sqlite3.connect(dbpath) as source, sqlite3.connect(backup) as target: source.backup(target)
            db.execute('CREATE TABLE IF NOT EXISTS voided_orders (id TEXT PRIMARY KEY, payload TEXT NOT NULL, status_payload TEXT, reason TEXT NOT NULL, corrected_at TEXT NOT NULL)')
            for i,p,o in bad:
                status=db.execute('SELECT payload FROM order_status WHERE id=?',(i,)).fetchone()
                if db.execute('SELECT 1 FROM closures WHERE id=?',(i,)).fetchone(): raise ValueError('Manual closure exists; review required')
                db.execute('INSERT INTO voided_orders VALUES (?,?,?,?,?)',(i,p,status[0] if status else None,'Trader confirmed misdated duplicate of 2026-12-01 instructions',stamp))
                db.execute('DELETE FROM original_orders WHERE id=?',(i,))
                db.execute('DELETE FROM order_status WHERE id=?',(i,))
                db.execute('DELETE FROM matching_cache WHERE group_key=?',(json.dumps([o['bank'],o['account'],o['key'],o['side']],ensure_ascii=False,sort_keys=True),))
            print('CORRECTED: 12 orders voided; backup:',backup)

if __name__=='__main__': main()
