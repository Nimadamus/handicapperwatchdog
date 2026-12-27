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
  self.p={'slug':'th-1003','league':'NBA','matchup':'demo','bet_type':'Spread','selection':'private marker','odds':-110,'line':1,'units':1,'start':self.iso(900),'lead_min':16.5}
 def tearDown(self):
  build.PRO_KEY=self.old
  self.temp.cleanup()
 def iso(self,seconds):
  return datetime.datetime.fromtimestamp(self.now+seconds,datetime.timezone.utc).isoformat()
 def save(self,rows,delta=0):
  self.src.write_text(json.dumps({'board_baked_at':self.iso(delta),'picks':rows}))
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
  self.cache.write_text(build.seal('ranked-pending-cache-v2',{'board_baked_at':self.iso(0),'picks':[self.p]}))
  self.save([self.p]);self.assertEqual(self.read()['source'],'fresh')
  self.assertFalse(self.cache.exists())
  self.src.write_text('bad')
  self.assertIsNone(self.read(20))
  self.cache.write_text(build.seal('ranked-pending-cache-v2',{'board_baked_at':self.iso(0),'picks':[self.p]}))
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
   item=dict(self.p,cpicks=0,tier='untracked',id='abcdef1234',start=(now+datetime.timedelta(hours=1)).isoformat())
   del item['slug'],item['lead_min']
   item['posted_at']=self.iso(-90)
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
  for entry in [dict(odds=99),dict(line='x'),dict(units=0),dict(lead_min='soon'),dict(start=self.iso(-1)),dict(start=self.iso(900).replace('+00:00','')),dict(post_url='private'),dict(post_text='private'),dict(selection='see https://x.test'),dict(matchup='<b>')]:
   self.save([dict(self.p,**entry)])
   self.assertFalse(self.read()['by_id'],entry)
  # No line check, no minimum record and no 36 hour limit: the same open picks the TMR Pro Board lists.
  self.save([self.p,dict(self.p,selection='other',odds=None,start=self.iso(7*86400),lead_min=None)])
  rows=self.read()['by_id']['0123456789']
  self.assertEqual([r['odds'] for r in rows],[-110,None])
  self.assertIsNone(rows[1]['posted_at'])
  with self.assertRaises(ValueError):feed.normalize({'schema':2,'picks':[],'board_baked_at':self.iso(0)},self.now)
 def test_board_counts_and_badges(self):
  from tools import retention as rt
  row=lambda cid,n,u:dict(id=cid,w=n,l=0,p=0,picks=n,units=u,roi=1,tier='established' if n>=100 else 'small',name='x',bs={})
  index=[row('a'*10,120,5.0),row('b'*10,3,1.0),row('c'*10,150,-4.0)]
  pick=lambda s:dict(league='NBA',matchup='m',selection='secret side',bet_type='Spread',odds=None,line=None,units=None,start=self.iso(s),posted_at=None)
  board=rt.pending_board({'by_id':{'a'*10:[pick(60),pick(5*86400),pick(-5)],'b'*10:[pick(60)],'f'*10:[pick(60)]}},index,self.now)
  self.assertEqual([r['id'][0] for r in board],['a','b','a'])
  counts=rt.pending_counts(board,self.now)
  self.assertEqual(counts,{'a'*10:[2,1],'b'*10:[1,1]})
  self.assertEqual(rt.badge_ids(index),['a'*10])
  self.assertEqual(rt.badge_text(0,0),'')
  self.assertEqual(rt.badge_html(0,0,'x'),'')
  self.assertEqual(rt.badge_text(2,1),'1 Active Pending Pick Tonight')
  self.assertEqual(rt.badge_text(3,0),'3 Active Pending Picks')
  site=self.path/'site';(site/'data/p').mkdir(parents=True);(site/'handicappers').mkdir();(site/'reviews').mkdir()
  for r in index:
   (site/'data/p'/(r['id']+'.json')).write_text('{}');(site/'handicappers'/(r['id']+'.html')).write_text('<h1 class="idc">x</h1>')
  (site/'reviews/a.html').write_text('<h1>r</h1>')
  self.assertEqual(rt.apply_badges(site,index,counts,self.iso(0),lambda r:'handicappers/%s.html'%r['id']),1)
  from tools import review_live as rl
  self.assertEqual(rl.write(site,index,lambda r:r['id'],counts,self.iso(0)),1)
  page=(site/'reviews/a.html').read_text();live=json.loads((site/'data/review_live.json').read_text())
  self.assertEqual(live['badge']['n'],sum(v[0] for v in counts.values()));self.assertNotIn('Active Pending',page)
  (site/'reviews/a.html').write_text('<h1>r</h1>')
  rl.write(site,index,lambda r:r['id'],{},None)
  self.assertEqual((site/'reviews/a.html').read_text(),page);self.assertIsNone(json.loads((site/'data/review_live.json').read_text())['badge'])
  out=''.join(p.read_text() for p in site.rglob('*') if p.is_file())
  for word in ('secret side','NBA','Spread'):self.assertNotIn(word,out)
  self.assertEqual((site/'data/p'/('c'*10+'.json')).read_text(),'{}')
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
