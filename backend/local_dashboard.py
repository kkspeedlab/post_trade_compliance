"""Local dashboard; no cloud upload or Microsoft permissions required."""
import json
import subprocess
import sys
import secrets
from datetime import date
from execution_lock import execution_lock
import sqlite3
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
DB=ROOT/'private/reconciliation.sqlite3'
RESTRICTIONS_DB=ROOT/'private/investment_restrictions.sqlite3'
TOKEN=secrets.token_urlsafe(32)
HTML="""<!doctype html><html><head><meta charset="utf-8"><title>RM-204 Post-Trade Compliance</title><style>
body{font:15px system-ui;background:#f4f6f9;color:#203047;margin:32px}section{background:white;padding:20px;margin:18px 0;border:1px solid #dce2ea;border-radius:8px}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:9px;border-bottom:1px solid #ddd}button{padding:9px 16px}h1{margin-bottom:4px}small{color:#657184}button{cursor:pointer;border:1px solid #cbd5e1;border-radius:6px;background:white}button.primary{background:#174e86;color:white;font-weight:bold}button:disabled{opacity:.5;cursor:wait}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.metric{background:#eef3f9;padding:16px;border-radius:8px}.metric strong{display:block;font-size:26px}.flow{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}.flow article{border:1px solid #dce2ea;padding:15px;border-radius:8px}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:420px;overflow:auto}code{overflow-wrap:anywhere}nav a{margin-right:20px;color:#174e86}</style></head><body>
<small>RM-204 · Investment Controlling</small><h1>Post-Trade Compliance</h1><nav><a href="#overview">Overview</a><a href="#workflow">Process overview</a><a href="#trade">Trade reconciliation</a><a href="#restrictions">Investment restrictions</a><a href="#execution">Execution logs</a></nav><section id="overview"><h2>Daily control centre</h2><button class="primary" onclick="runAll(this)">Run All Compliance Checks</button> <button onclick="load()">Refresh</button><p><small>Automatic schedule configured: weekdays 11:00 (Windows Task Scheduler; not live-verified)</small></p><div class="metrics"><div class="metric">Registered orders<strong id="mOrders">—</strong></div><div class="metric">Outstanding orders<strong id="mOpen">—</strong></div><div class="metric">Registered reports<strong id="mReports">—</strong></div><div class="metric">Latest full run<strong id="mRun">—</strong><small id="mTime"></small></div></div></section> <button onclick="runRecon(this)">Run Reconciliation</button> <label><input type="checkbox" id="openOnly" onchange="load()"> Outstanding only</label><details><summary>Local source settings</summary><label>Orders folder <input id="ordersRoot" size="90"></label><br><label>Trade history <input id="history" size="90"></label><br><label>Compliance folder <input id="archiveRoot" size="90"></label></details><section id="execution"><h2>Execution logs</h2><button onclick="latestLog()">View latest full-run log</button><pre id="log"></pre></section><p id="status"></p>
<section id="trade"><h2>Trade reconciliation</h2><p id="summary"></p><table id="orders"></table></section>
<section><h2>Report history</h2><table id="reports"></table></section>
<section id="restrictions"><h2>Investment Restrictions</h2><label>Allocation folder <input id="allocationRoot" size="75"></label> <button onclick="runRestrictions(this)">Run Investment Restrictions</button><p id="restrictionSummary"></p><table id="restrictionReports"></table></section>
<section id="workflow"><h2>Process overview</h2><div class="flow"><article><h3>1 · Portfolio manager / trader</h3>Original UBS / HSBC orders → pre-trade PASS → original workbook archived in RM-889 Pre Trade Checks / YYYY-MM-Mon → sent to bank.</article><article><h3>2 · Banks and daily reporting</h3>HSBC, UBS, JPM feeds → consolidated trades history (Advisory_Daily / Daily Trades / COMBINED_Trades_History.xlsx) and combined daily allocation (C:/daily reports/SFTP_COMB/Daily_Allocation).</article><article><h3>3 · Start</h3>Task Scheduler or Run All → <code>backend/run_daily_compliance.py</code> → independent modules.</article><article><h3>4 · Trade reconciliation</h3><code>run_preview.py → post_trade_reconcile.py → incremental.py / archive_check.py</code><p>Match original orders to bank evidence; defer outstanding or affected reports.</p><code>private/reconciliation.sqlite3</code></article><article><h3>5 · Investment restrictions</h3><code>investment_restrictions.py</code><p>Six limits per account, every available valuation day.</p><code>private/investment_restrictions.sqlite3</code></article><article><h3>6 · Compliance review</h3>PDFs → RM-204 Investment Controlling / YYYY-MM-Mon / Trade Reconciliation or Investment Restrictions / account.<p>Run logs → <code>private/logs</code>. Compliance reviews reports and exceptions.</p></article></div><h3>Configured source and archive locations</h3><pre id="flowPaths"></pre></section><script>
const token='__TOKEN__';
async function latestLog(){try{const r=await fetch('/api/latest-log');const d=await r.json();document.getElementById('log').textContent=d.output||'No full-run log yet';}catch(e){document.getElementById('status').textContent=e.message}}
async function runAll(b){const settings={};for(const k of ['ordersRoot','history','archiveRoot','allocationRoot']){settings[k]=document.getElementById(k).value;if(!settings[k]){document.getElementById('status').textContent='Enter all four source settings';return}localStorage.setItem(k,settings[k])}if(!confirm('Run both compliance modules and archive completed reports?'))return;b.disabled=true;document.getElementById('status').textContent='Running both modules…';try{await action({action:'all',...settings});await latestLog()}catch(e){document.getElementById('status').textContent=e.message}finally{b.disabled=false;await load()}}
async function action(payload){const r=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify(payload)});const d=await r.json();document.getElementById('log').textContent=d.output;await load();if(!r.ok)throw Error(d.output)}
async function runRecon(b){b.disabled=true;try{const settings={};for(const k of ['ordersRoot','history','archiveRoot']){settings[k]=document.getElementById(k).value;localStorage.setItem(k,settings[k])}if(!confirm('Run reconciliation and archive completed reports?'))return;await action({action:'run',...settings})}catch(e){document.getElementById('status').textContent=e.message}finally{b.disabled=false}}
for(const k of ['ordersRoot','history','archiveRoot'])document.getElementById(k).value=localStorage.getItem(k)||'';
document.getElementById('allocationRoot').value=localStorage.getItem('allocationRoot')||'';
async function runRestrictions(b){b.disabled=true;try{const allocationRoot=document.getElementById('allocationRoot').value,archiveRoot=document.getElementById('archiveRoot').value;if(!allocationRoot||!archiveRoot)throw Error('Enter allocation and compliance folders');localStorage.setItem('allocationRoot',allocationRoot);localStorage.setItem('archiveRoot',archiveRoot);if(!confirm('Run daily investment restrictions and archive reports?'))return;await action({action:'restrictions',allocationRoot,archiveRoot})}catch(e){document.getElementById('status').textContent=e.message}finally{b.disabled=false}}
async function closeOrder(id){const reason=prompt('Closure reason (optional). Cancel to abort.');if(reason===null||!confirm('Close remaining quantity without recording execution?'))return;try{await action({action:'close',id,reason})}catch(e){document.getElementById('status').textContent=e.message}}
function table(id,headers,rows){const t=document.getElementById(id);t.replaceChildren();for(const [i,row] of [headers,...rows].entries()){const tr=t.insertRow();for(const v of row){const c=document.createElement(i?'td':'th');if(v instanceof Node)c.append(v);else c.textContent=v??'';tr.append(c)}}}
async function load(){try{const r=await fetch('/api/register');if(!r.ok)throw Error(await r.text());const d=await r.json();document.getElementById('mOrders').textContent=d.orders.length;document.getElementById('mOpen').textContent=d.orders.filter(o=>!['Fully Executed','Manually Closed'].includes(o.status)).length;document.getElementById('mReports').textContent=d.reports.length+d.restrictions.length;document.getElementById('mRun').textContent=d.latest.status;document.getElementById('mTime').textContent=d.latest.name;document.getElementById('flowPaths').textContent=['ordersRoot','history','allocationRoot','archiveRoot'].map(k=>k+': '+document.getElementById(k).value).join(String.fromCharCode(10));document.getElementById('summary').textContent=d.orders.length+' orders | '+d.orders.filter(o=>!['Fully Executed','Manually Closed'].includes(o.status)).length+' open';table('orders',['Date','Account','Bank','Instrument','Ordered','Executed','Unexecuted','Status','Order ID','Action'],d.orders.filter(o=>!document.getElementById('openOnly').checked||!['Fully Executed','Manually Closed'].includes(o.status)).map(o=>[o.day,o.account,o.bank,o.instrument,o.quantity,o.executed,o.quantity-o.executed,o.status,o.order_id,closureButton(o)]));table('reports',['Order date','Account','PDF','Available'],d.reports.map(o=>[o.day,o.account,pdfLink(o),o.available?'Yes':'No']));table('restrictionReports',['Valuation date','Account','Result','PDF','Available'],d.restrictions.map(o=>[o.day,o.account,o.result,pdfLink(o),o.available?'Yes':'No']));document.getElementById('restrictionSummary').textContent=d.restrictions.length+' registered daily reports';document.getElementById('status').textContent='Register loaded'}catch(e){document.getElementById('status').textContent=e.message}}
function closureButton(o){const b=document.createElement('button');b.textContent='Close';b.disabled=!['Partially Executed','Not Executed'].includes(o.status)||!!o.review;b.onclick=()=>closeOrder(o.order_id);return b}
function pdfLink(o){const a=document.createElement('a');a.textContent=o.pdf;if(o.available){a.href=(o.restriction?'/restriction-pdf/':'/pdf/')+o.id;a.target='_blank';a.rel='noopener'}return a}
load()</script></body></html>"""
def latest():
    files=sorted((ROOT/'private/logs').glob('daily_compliance_*.log'),reverse=True)
    if not files: return dict(status='No log',name='',output='')
    f=files[0]; output=f.read_text(encoding='utf-8',errors='replace')
    status=next((line.split(':',1)[1].strip() for line in reversed(output.splitlines()) if line.startswith('FINAL STATUS:')),'Incomplete / running')
    return dict(status=status,name=f.name,output=output)

def restriction_result(path):
    try:
        from pypdf import PdfReader
        import re
        m=re.search(r'Overall result:\s*(PASS|FAIL)',PdfReader(path).pages[0].extract_text())
        return m.group(1) if m else 'Unknown'
    except Exception: return 'Unknown'

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/favicon.ico':
            self.send_response(204);self.end_headers();return
        if path=='/':
            data=HTML.replace('__TOKEN__',TOKEN).encode();kind='text/html; charset=utf-8'
        elif path=='/api/latest-log':
            data=json.dumps(latest()).encode();kind='application/json'
        elif path=='/api/register':
            try:
                with sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True) as db:
                    orders=[json.loads(r[0]) for r in db.execute('SELECT payload FROM order_status')]
                    reports=[dict(id=i,day=d,account=a,pdf=Path(p).name,available=Path(p).is_file()) for i,d,a,p in db.execute('SELECT rowid,day,account,pdf FROM report_register ORDER BY day DESC,account')]
                restrictions=[]
                if RESTRICTIONS_DB.is_file():
                    with sqlite3.connect(RESTRICTIONS_DB.as_uri()+'?mode=ro',uri=True) as db:
                        restrictions=[dict(id=i,day=d,account=a,pdf=Path(p).name,available=Path(p).is_file(),restriction=True,result=restriction_result(p)) for i,d,a,p in db.execute('SELECT rowid,day,account,pdf FROM reports ORDER BY day DESC,account')]
                data=json.dumps(dict(orders=orders,reports=reports,restrictions=restrictions,latest={k:v for k,v in latest().items() if k!='output'})).encode();kind='application/json'
            except Exception as exc:
                self.send_error(503,'Register unavailable');return
        elif path.startswith(('/pdf/','/restriction-pdf/')):
            try:
                restriction=path.startswith('/restriction-pdf/')
                database=RESTRICTIONS_DB if restriction else DB
                with sqlite3.connect(database.as_uri()+'?mode=ro',uri=True) as db:
                    row=db.execute('SELECT pdf FROM reports WHERE rowid=?' if restriction else 'SELECT pdf FROM report_register WHERE rowid=?',(int(path.split('/')[-1]),)).fetchone()
                file=Path(row[0]);assert file.suffix.lower()=='.pdf';data=file.read_bytes();kind='application/pdf'
            except Exception:
                self.send_error(404);return
        else:
            self.send_error(404);return
        self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def do_POST(self):
        if self.path!='/api/action' or self.headers.get('X-Local-Token')!=TOKEN or self.headers.get('Origin')!='http://127.0.0.1:8765':
            self.send_error(403);return
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=65536: raise ValueError('Invalid request')
            d=json.loads(self.rfile.read(n))
            if d['action']=='all':
                args=['backend/run_daily_compliance.py','--orders-root',d['ordersRoot'],'--history',d['history'],'--allocation-root',d['allocationRoot'],'--archive-root',d['archiveRoot']]
            elif d['action']=='run':
                args=['backend/run_preview.py','--orders-root',d['ordersRoot'],'--history',d['history'],'--archive-root',d['archiveRoot'],'--archive']
            elif d['action']=='restrictions':
                args=['backend/investment_restrictions.py','--allocation-root',d['allocationRoot'],'--archive-root',d['archiveRoot'],'--archive']
            elif d['action']=='close':
                args=['backend/manage_orders.py','close',d['id'],'--reason='+d.get('reason','')]
            else: raise ValueError('Unknown action')
            from contextlib import nullcontext
            with (nullcontext() if d['action']=='all' else execution_lock()):
                result=subprocess.run([sys.executable,'-X','utf8',*args],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
            output=result.stdout+result.stderr
            if d['action']=='all' and result.returncode in (0,1,2):
                output += '\n'+latest()['output']
            code=200 if result.returncode==0 or (d['action'] in ('all','run') and result.returncode==2) else 400
        except Exception as exc:
            output=str(exc);code=400
        data=json.dumps({'output':output}).encode()
        self.send_response(code);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(data)
if __name__=='__main__':
    print('Open http://127.0.0.1:8765')
    HTTPServer(('127.0.0.1',8765),Handler).serve_forever()
