"""Computation A: numpy vector path. Writes a.json"""
import json,gzip,numpy as np
i=json.load(open('raw/index.json',encoding='utf-8'));cap={r['id']:r for r in i['cappers']}
L=json.load(gzip.open('raw/ledgers.json.gz','rb'))
acc=[];rows=[]
for a,(k,v) in enumerate(L):
  acc.append(k)
  for j,(d,sp,mk,o,u,r,pl,ld) in enumerate(reversed(v)): rows.append((a,j,int(d.replace('-','')),{'W':1,'L':-1,'P':0}[r],np.nan if o is None else o,u,pl or 0,0 if ld is None else ld))
R=np.array(rows,float);A=R[:,0].astype(int);n=len(acc)
priced=~np.isnan(R[:,4]);res=R[:,3];pl=R[:,6];stake=R[:,5]
S=lambda m:np.bincount(A[m],minlength=n)
W,Lo,P,Pr=S(res==1),S(res==-1),S(res==0),S(priced)
T=W+Lo+P;pu=np.bincount(A,weights=pl,minlength=n);stk=np.bincount(A,weights=stake,minlength=n)
roi=np.divide(pu,stk,out=np.full(n,np.nan),where=stk>0)*100
siteroi=np.divide(pu,W+Lo,out=np.full(n,np.nan),where=(W+Lo)>0)*100
out={}
rng=np.random.default_rng(20261227)
def boot(mask):
  ix=np.where(mask)[0];a=pu[ix];b=stk[ix];q=[]
  for _ in range(4000):
    s=rng.integers(0,len(ix),len(ix));q.append(a[s].sum()/b[s].sum()*100)
  return [round(float(x),2) for x in np.percentile(q,[2.5,97.5])]
out['all']=dict(picks=len(R),accts=n,w=int(W.sum()),l=int(Lo.sum()),p=int(P.sum()),priced=int(priced.sum()),units=round(float(pu.sum()),2),roi=round(float(pu.sum()/stk.sum()*100),3),win=round(float(W.sum()/(W+Lo).sum()*100),2),ci=boot(stk>0),d0=int(R[:,2].min()),d1=int(R[:,2].max()))
sz={}
for nm,lo,hi in [('1-19',1,19),('20-49',20,49),('50-99',50,99),('100-199',100,199),('200-399',200,399),('400+',400,10**9),('100+',100,10**9),('20-99',20,99),('300+',300,10**9)]:
  m=(T>=lo)&(T<=hi)&(stk>0);q=np.percentile(roi[m],[10,25,50,75,90])
  sz[nm]=dict(accts=int(((T>=lo)&(T<=hi)).sum()),priced_accts=int(m.sum()),picks=int(T[(T>=lo)&(T<=hi)].sum()),up=int((pu[m]>0.0049).sum()),down=int((pu[m]<-0.0049).sum()),units=round(float(pu[m].sum()),2),roi=round(float(pu[m].sum()/stk[m].sum()*100),3),q=[round(float(x),2) for x in q],ci=boot(m),ge10=int((roi[m]>=10).sum()),ge5=int((roi[m]>=5).sum()),le10=int((roi[m]<=-10).sum()))
out['size']=sz
est=T>=100;e=np.where(est)[0]
bins=[-1e9,-20,-15,-10,-5,0,5,10,15,20,1e9]
out['hist']=np.histogram(roi[e],bins)[0].tolist()
# significance: z vs break-even, using account's own per pick pl
z=[]
for a in e:
  x=pl[(A==a)&priced];z.append(x.mean()/(x.std(ddof=1)/len(x)**.5))
z=np.array(z);out['z']=dict(gt196=int((z>1.96).sum()),lt196=int((z<-1.96).sum()),n=len(z),gt3=int((z>3).sum()))
# halves: chronological (ledger reversed), first floor(n/2)
idx=R[:,1];half=idx<np.array(T//2)[A]
h1=np.bincount(A[half],weights=pl[half],minlength=n)/np.maximum(1,np.bincount(A[half],weights=stake[half],minlength=n))*100
h2=np.bincount(A[~half],weights=pl[~half],minlength=n)/np.maximum(1,np.bincount(A[~half],weights=stake[~half],minlength=n))*100
def grp(m):
  b=[];ix=np.where(m)[0]
  for _ in range(4000):
    b.append(h2[rng.choice(ix,len(ix))].mean())
  return dict(n=int(m.sum()),h1=round(float(h1[m].mean()),2),h2=round(float(h2[m].mean()),2),ci=[round(float(x),2) for x in np.percentile(b,[2.5,97.5])],up2=int((h2[m]>0).sum()),picks=int(T[m].sum()))
h=out['halves']={}
h['hot10']=grp(est&(h1>=10));h['mid']=grp(est&(h1<10)&(h1>-10));h['cold10']=grp(est&(h1<=-10));h['all']=grp(est)
order=e[np.argsort(-h1[e],kind='stable')];q=len(e)//4
for nm,ix in [('q1',order[:q]),('q4',order[-q:]),('q2',order[q:2*q]),('q3',order[2*q:-q])]:
  m=np.zeros(n,bool);m[ix]=1;h[nm]=grp(m)
h['corr']=round(float(np.corrcoef(h1[e],h2[e])[0,1]),3)
c=[];
for _ in range(4000):
  s=rng.choice(e,len(e));c.append(np.corrcoef(h1[s],h2[s])[0,1])
h['corr_ci']=[round(float(x),3) for x in np.percentile(c,[2.5,97.5])]
h['pairs']=[[round(float(h1[a]),2),round(float(h2[a]),2)] for a in e]
# prices, sport, month, leads
def cut(m):
  m=m&priced;u=np.bincount(A[m],weights=pl[m],minlength=n);s=np.bincount(A[m],weights=stake[m],minlength=n);ix=np.where(s>0)[0];b=[]
  for _ in range(2000):
    t=rng.choice(ix,len(ix));b.append(u[t].sum()/s[t].sum()*100)
  return dict(picks=int(m.sum()),accts=len(ix),win=round(float((res[m]==1).sum()/max(1,(res[m]!=0).sum())*100),2),units=round(float(pl[m].sum()),1),roi=round(float(pl[m].sum()/stake[m].sum()*100),2),ci=[round(float(x),2) for x in np.percentile(b,[2.5,97.5])])
O=np.nan_to_num(R[:,4]);
out['price']={k:cut(m) for k,m in {'-201 or shorter':O<=-201,'-151 to -200':(O<=-151)&(O>-201),'-111 to -150':(O<=-111)&(O>-151),'-110 to -101':(O<=-101)&(O>-111),'-100 to +149':(O>=-100)&(O<150)&(O!=0),'+150 to +249':(O>=150)&(O<250),'+250 or longer':O>=250}.items()}
sp=np.array([x[1] for k,v in L for x in reversed(v)]);mk=np.array([x[2] for k,v in L for x in reversed(v)])
out['sport']={k:cut(sp==k) for k in ['NFL','NCAAF','NBA','NCAAB','NHL','MLB']};out['sport']['Other']=cut(~np.isin(sp,['NFL','NCAAF','NBA','NCAAB','NHL','MLB']))
out['market']={k:cut(mk==k) for k in ['Spread','Moneyline','Total']};out['market']['Other']=cut(~np.isin(mk,['Spread','Moneyline','Total']))
out['month']={str(k):cut((R[:,2]//100)==k) for k in (202609,202610,202611,202612)}
out['no_long']=cut(O<250)
# cadence of established
span=np.array([ (np.datetime64(L[a][1][0][0])-np.datetime64(L[a][1][-1][0])).astype(int)+1 for a in e]);pm=T[e]/span*30
out['cadence']=dict(q=[round(float(x),1) for x in np.percentile(pm,[25,50,75])],units_q=[round(float(x),2) for x in np.percentile(pu[e]/span*30,[10,25,50,75,90])])
um=pu[e]/span*30
out['fee']={str(f):{str(s):int((um*s>f).sum()) for s in (10,25,50,100)} for f in (50,100,200)}
src=np.array([cap[k].get('src') or 'Other' for k in acc]);out['src']={s:dict(accts=int((src==s).sum()),est=int((est&(src==s)).sum()),picks=int(T[src==s].sum())) for s in sorted(set(src))}
out['site']=dict(est_up=int((siteroi[e]>0).sum()),est_flat=int((np.abs(pu[e])<.005).sum()))
json.dump(out,open('a.json','w'));print(json.dumps({k:({a:b for a,b in v.items() if a!='pairs'} if isinstance(v,dict) else v) for k,v in out.items()},indent=0).replace('\n',' '))
