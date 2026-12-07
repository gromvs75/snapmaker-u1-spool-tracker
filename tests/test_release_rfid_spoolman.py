"""Run against TRACKER_RELEASE_SRC, on a disposable DB and local HTTP server."""
import copy
import json
import os
from pathlib import Path
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import uuid

import pytest
if not os.environ.get('TRACKER_RELEASE_SRC'):
 pytest.skip('Requires the generated release source',allow_module_level=True)
sys.path.insert(0,os.environ['TRACKER_RELEASE_SRC'])
from tracker_uid_catalog import UidCatalog
from tracker_uid_accounting import UidAccounting
from tracker_uid_library import Library
from tracker_uid_discovery import Discovery
from tracker_desktop_inventory import context
from tracker_desktop_spoolman import change
from tracker_uid_spoolman import Client,catalog_item
from tracker_uid_delivery import Delivery
from tracker_uid_sender import Sender

UID='04AABBCCDDEEFF'
TAG=dict(schema=1,format='opentag',uid=UID,identity='opentag:chip:'+UID,manufacturer='Example',
 material='PETG',name='PETG',material_id='opentag:PETG',variant_id='Basic',colors=['808080'],color='808080',
 alpha=255,diameter_mm=1.75,nominal_weight_g=1000,nozzle_min_c=230,nozzle_max_c=250,bed_c=70)

def fleet():
 return {'p':dict(printer_id='p',name='Isolated',state='ready',printer_connected=True,print_state='standby',
  feeders={'0':{'state':'fed'}},channels={'0':dict(state='present',uid=UID,age_seconds=0,tag=copy.deepcopy(TAG))})}

@pytest.fixture
def bench(tmp_path):
 c=UidCatalog(tmp_path/'db');a=UidAccounting(c);l=Library(a);d=Discovery(l,auto_complete=True);f=fleet()
 d.refresh(f);delivery=Delivery(a)
 l.save_settings({'printers':[{'id':'p','name':'Isolated','url':'http://127.0.0.1:19000'}],
  'selected_printer':'p','spoolman_url':'http://127.0.0.1:18899','spoolman_mode':'send'},l.settings()['revision'])
 with c.db:c.db.execute('UPDATE uid_spools SET remaining_mg=750000 WHERE uid=?',(UID,))
 yield l,d,f,delivery
 c.close()

def catalog(l,url=None,rid=42):
 url=url or l.settings()['values']['spoolman_url']
 return l.cache_catalog(url,{str(rid):catalog_item({'id':rid,'filament':{'name':'Same or different name','material':'PLA'},'remaining_weight':950})})

def ctx(l,f):
 with l.accounting.transaction():return context(l,f)

def attach(l,f,cat,rid=42,request=None):
 req=request or dict(action='attach',data={'id':rid,'slot':0,'catalog_revision':cat['revision']},
 expected_revision=ctx(l,f)['revision'],request_id=uuid.uuid4().hex,confirmed=True)
 return change(l,**req,fleet=f),req

def test_link_preserves_uid_balance_history_and_catalog_refresh(bench):
 l,d,f,delivery=bench;sid=l.catalog.spool(UID)['spool_id'];cat=catalog(l)
 before=l.snapshot()['spools'][0]
 result,req=attach(l,f,cat)
 assert result['spool_id']==sid and result['status']=='linked'
 assert change(l,**req,fleet=f)==result
 assert len(l.snapshot()['spools'])==1
 assert l.snapshot()['spools'][0]['remaining_mg']==750000
 assert l.snapshot()['spools'][0]['name']==before['name']
 catalog(l);d.refresh(f)
 assert l.catalog.spool(UID)['remaining_mg']==750000
 assert not l.db.execute('SELECT * FROM manual_assignments').fetchall()
 assert not l.db.execute('SELECT * FROM uid_debits').fetchall()

@pytest.mark.parametrize('bad',['offline','conflict','printing','active','other_link','duplicate_remote','archive','catalog','revision'])
def test_unsafe_link_creates_no_spool_or_remote_write(bench,bad):
 l,d,f,_=bench;cat=catalog(l);sid=l.catalog.spool(UID)['spool_id']
 req=dict(action='attach',data={'id':42,'slot':0,'catalog_revision':cat['revision']},
 expected_revision=ctx(l,f)['revision'],request_id=uuid.uuid4().hex,confirmed=True)
 if bad=='offline':f['p']['state']='offline';f['p']['printer_connected']=False
 elif bad=='conflict':f['p']['channels']['1']=copy.deepcopy(f['p']['channels']['0'])
 elif bad=='printing':f['p']['print_state']='printing'
 elif bad=='active':l.accounting.begin('p','job','1',['0'],'test',f)
 elif bad=='other_link':l.db.execute('INSERT INTO uid_remote_links VALUES(?,?,?)',(sid,'http://127.0.0.1:18899',77));l.db.commit()
 elif bad=='duplicate_remote':l.create('Different physical spool',950,fleet=f,remote={'url':'http://127.0.0.1:18899','id':42,'revision':cat['revision']})
 elif bad=='archive':
  row=l.db.execute('SELECT payload FROM spool_details WHERE spool_id=?',(sid,)).fetchone();details=json.loads(row[0]);details['archived']=True
  with l.db:l.db.execute('UPDATE spool_details SET payload=? WHERE spool_id=?',(json.dumps(details),sid))
 elif bad=='catalog':
  l.cache_catalog('http://127.0.0.1:18899',{'42':catalog_item({'id':42,'filament':{'name':'Changed','material':'PLA'},'remaining_weight':900})})
 if bad!='revision':req['expected_revision']=ctx(l,f)['revision']
 else:req['expected_revision']='stale'
 count=l.db.execute('SELECT count(*) FROM uid_spools').fetchone()[0]
 with pytest.raises(ValueError):change(l,**req,fleet=f)
 assert l.db.execute('SELECT count(*) FROM uid_spools').fetchone()[0]==count
 assert not l.db.execute('SELECT * FROM uid_remote_outbox').fetchall()

@pytest.mark.parametrize('lose_response',[False,True])
def test_rfid_to_http_delivery_retry_and_reopen_no_double_debit(bench,lose_response):
 l,d,f,delivery=bench
 state={'remaining':950.,'writes':0}
 def raw():return {'id':42,'filament':{'name':'Server spool','material':'PETG'},'remaining_weight':state['remaining']}
 class Handler(BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def reply(self,data):
   body=json.dumps(data).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
  def do_GET(self):
   if self.path=='/api/v1/info':self.reply({'version':'0.27.1'})
   elif self.path.startswith('/api/v1/spool?'):self.reply([raw()])
   elif self.path=='/api/v1/spool/42':self.reply(raw())
   else:self.send_error(404)
  def do_PUT(self):
   assert self.path=='/api/v1/spool/42/use'
   data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
   assert data=={'use_weight':12.5}
   state['writes']+=1;state['remaining']-=data['use_weight']
   if lose_response:
    self.connection.shutdown(socket.SHUT_RDWR);self.connection.close()
   else:self.reply(raw())
 server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever);thread.start()
 try:
  url=f'http://127.0.0.1:{server.server_port}'
  l.save_settings({'spoolman_url':url},l.settings()['revision'])
  cat=l.cache_catalog(url,Client(url).catalog());attach(l,f,cat)
  key=l.accounting.begin('p','print','1',['0'],'test',f)
  assert l.accounting.apply(key,1,{'0':12500},state='completed',source='test',basis='motion_estimate')!='duplicate'
  assert l.accounting.apply(key,1,{'0':12500},state='completed',source='test',basis='motion_estimate')=='duplicate'
  assert l.catalog.spool(UID)['remaining_mg']==737500
  class Owner:
   def call(self,name,*args,**kwargs):
    if name=='settings':return l.settings()
    return {'delivery_list':delivery.list,'delivery_decide':delivery.decide,'delivery_claim':delivery.claim,'delivery_finish':delivery.finish,'delivery_audit':delivery.audit}[name](*args,**kwargs)
  owner=Owner();sender=Sender(owner,[url]);row=delivery.list()[0]
  req=dict(operation_id=row['operation_id'],expected_revision=row['revision'],request_id='approve-use',confirmed=True,note='Verified isolated print')
  l.save_settings({'spoolman_mode':'read'},l.settings()['revision']);assert sender.confirm_send(**req)['status']=='disabled';assert state['writes']==0
  l.save_settings({'spoolman_mode':'send'},l.settings()['revision'])
  expected='uncertain' if lose_response else 'sent'
  assert sender.confirm_send(**req)['status']==expected
  assert sender.confirm_send(**req)['status']==expected
  assert state['writes']==1 and state['remaining']==937.5
  delivery=Delivery(l.accounting)
  assert sender.send_one() in ('blocked','idle')
  assert state['writes']==1
  l.cache_catalog(url,Client(url).catalog());d.refresh(f)
  assert l.catalog.spool(UID)['remaining_mg']==737500
  assert l.db.execute('SELECT count(*) FROM uid_debits').fetchone()[0]==1
 finally:server.shutdown();server.server_close();thread.join()
