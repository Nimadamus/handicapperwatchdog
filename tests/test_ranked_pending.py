import sys,unittest,json,time,tempfile,datetime,secrets
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from io import BytesIO
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import build
from tools import ranked_pending as feed,contest_top as ct

class Pending(unittest.TestCase):
 def setUp(self):
  self.old=build.PRO_KEY
  build.PRO_KEY=secrets.token_bytes(32)
  self.temp=tempfile.TemporaryDirectory()
  self.path=Path(self.temp.name)
  self.src=self.path/'origin.json'
  self.cache=self.path/'cache.bin'
  self.now=1800000000
  self.p={'slug':'th-1003','league':'NBA','matchup':'demo','selection':'private marker','start':self.iso(900),'posted_at':self.iso(-90),'market':'spread','side':'home','line':1,'odds':-110,'verified':True,'bet_type':'Spread'}
 def tearDown(self):
  build.PRO_KEY=self.old
  self.temp.cleanup()
 def iso(self,seconds):
  return datetime.datetime.fromtimestamp(self.now+seconds,datetime.timezone.utc).isoformat()
 def save(self,rows,delta=0):
  self.src.write_text(json.dumps({'schema':2,'board_baked_at':self.iso(delta),'picks':rows}))
 def read(self,elapsed=0):
  return feed.load('file:'+str(self.src),'fixture',lambda _: '0123456789',build.seal,build.unseal,self.cache,lambda:self.now+elapsed,lambda _:None)
 def test_projection(self):
  self.save([self.p,self.p,dict(self.p,start=self.iso(-1)),dict(self.p,start='bad'),dict(self.p,slug='not-public')])
  data=self.read()
  self.assertEqual(len(data['by_id']['0123456789']),1)
  self.assertNotIn('forbidden',str(data))
  self.assertFalse(self.cache.exists())
  self.assertNotIn('th-1003',str(data))
 def test_outage_expiry_recovery(self):
  self.cache.write_text(build.seal('ranked-pending-cache-v2',{'schema':2,'board_baked_at':self.iso(0),'picks':[self.p]}))
  self.save([self.p]);self.assertEqual(self.read()['source'],'fresh')
  self.assertFalse(self.cache.exists())
  self.src.write_text('bad')
  self.assertIsNone(self.read(20))
  self.cache.write_text(build.seal('ranked-pending-cache-v2',{'schema':2,'board_baked_at':self.iso(0),'picks':[self.p]}))
  self.assertIsNone(self.read(20))
  self.save([]);self.assertEqual(self.read()['source'],'fresh')
 def test_bad_clock_or_corrupt_cache(self):
  self.save([self.p],-5500);self.assertIsNone(self.read())
  self.save([self.p],90);self.assertIsNone(self.read())
  self.cache.write_text('bad');self.assertIsNone(self.read())
 def test_auth_rejection(self):
  self.save([self.p]);self.read()
  with patch('urllib.request.build_opener') as op:
   op.return_value.open.side_effect=HTTPError('url',403,'',{},BytesIO())
   self.assertIsNone(feed.load('https://wd.trustmyrecord.com/api/hwd/pending','fixture',str,build.seal,build.unseal,self.cache,lambda:self.now))
   self.assertEqual(op.return_value.open.call_count,1)
 def test_encrypted_candidate(self):
  from tools.check_pending_build import check
  target=self.path/'data/x'
  target.mkdir(parents=True)
  now=datetime.datetime.now(datetime.timezone.utc)
  ts=now.isoformat()
  (target.parent/'index.json').write_text(json.dumps({'meta':{'pro':{'pending_feed':True,'pending_baked_at':ts,'pending_count':1}}}))
  for source in ['fresh','cached']:
   item=dict(self.p,cpicks=101,tier='established',id='abcdef1234',start=(now+datetime.timedelta(hours=1)).isoformat())
   del item['slug']
   payload={'source':source,'baked_at':ts,'picks':[item]}
   (target/'pending.bin').write_text(build.seal_daily('pending',payload))
   check(self.path)
   with patch('time.time',return_value=time.time()+feed.MAX_AGE+600):check(self.path)
   with patch('time.time',return_value=time.time()+feed.MAX_AGE+1900):self.assertRaises(ValueError,check,self.path)
   if source=='cached':self.assertRaises(ValueError,check,self.path,True)
   else:
    with patch.object(build,'fetch_pending',return_value=dict(source='fresh',board_baked_at=ts,by_id={item['id']:[item]})):
     check(self.path,True)
    with patch.object(build,'fetch_pending',return_value=dict(source='fresh',board_baked_at=ts,by_id={item['id']:[dict(item,odds=99999)]})):
     self.assertRaises(ValueError,check,self.path,True)
 def test_evidence(self):
  for entry in [dict(verified=False),dict(line=31),dict(odds=99),dict(odds=2000),dict(posted_at=self.iso(-129601)),dict(posted_at=self.iso(10)),dict(post_url='private'),dict(side='over')]:
   self.save([dict(self.p,**entry)])
   self.assertFalse(self.read()['by_id'])
  self.save([self.p,dict(self.p,market='moneyline',line=None)])
  self.assertEqual(len(self.read()['by_id']['0123456789']),1)
  self.save([dict(self.p,odds=None),dict(self.p,market='moneyline',line=None,side='away',odds=None)])
  self.assertEqual([r['odds'] for r in self.read()['by_id']['0123456789']],[None,None])
  with self.assertRaises(ValueError):feed.normalize({'picks':[],'board_baked_at':self.iso(0)},self.now)
 def test_maintenance_after_one_sport(self):
  def sport(cid,n,names):
   if cid==ct.SPORTS[0][1]:
    return {'contestants':[{'picks':[{}]}]}
   ct.MAINTENANCE=True
   raise RuntimeError('contest site in maintenance')
  with patch.object(ct,'fetch_sport',side_effect=sport):
   self.assertIsNone(ct.fetch_top())
   self.assertTrue(ct.MAINTENANCE)
  ct.MAINTENANCE=False
 def test_shifted_pages_and_repeat_selections(self):
  def player(i):
   return dict(cid=str(i),rank=i,w=2,l=1,t=0,pct='67',units='1')
  pick=dict(d='example',m='A vs B',pick='A +2.5')
  with patch.object(ct,'_get',return_value=''),patch.object(ct,'parse_leaderboard',side_effect=[
      [player(1),player(2)],[player(2),player(3)]]),patch.object(ct,'parse_pending',return_value=[pick,pick]):
   board=ct.fetch_sport('fixture',3)
   self.assertEqual(len(board['contestants']),3)
   self.assertEqual(board['consensus'][0]['ranks'],[1,2,3])
   self.assertEqual(board['consensus'][0]['n'],3)
   self.assertNotIn('_voters',json.dumps(board))
 def test_maintenance(self):
  with patch('urllib.request.urlopen',side_effect=HTTPError('url',503,'',{},BytesIO(b'Site contests paused')) ) as op,patch('time.sleep'):
   self.assertIsNone(ct.fetch_top())
   self.assertTrue(ct.MAINTENANCE)
   self.assertEqual(op.call_count,1)
  ct.MAINTENANCE=False
if __name__=='__main__':unittest.main()
