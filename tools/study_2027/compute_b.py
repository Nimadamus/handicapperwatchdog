"""Computation B: pure Python, exact decimals, separate code path. Reads the raw ledgers, compares with a.json."""
import json,gzip,random,statistics as st
from decimal import Decimal as D
from collections import defaultdict,Counter
from datetime import date
a=json.load(open('a.json'))
idx={r['id']:r for r in json.load(open('raw/index.json',encoding='utf-8'))['cappers']}
led=dict(json.load(gzip.open('raw/ledgers.json.gz','rb'),parse_float=str))
def pay(o,r):  # P/L rebuilt from price and result, not read from the stored column
    if o is None: return D(0),D(0)
    o=D(str(o))
    if r=='P': return D(0),D(1)
    if r=='L': return D(-1),D(1)
    return (o/100 if o>0 else 100/-o),D(1)
pct=lambda v,p:(lambda s,k:s[int(k)]+(s[min(int(k)+1,len(s)-1)]-s[int(k)])*(k-int(k)))(sorted(v),(len(v)-1)*p/100)
bad=[];ok=0;maxd=0
def eq(nm,x,y,tol=0):
    global ok,maxd
    x=float(x);y=float(y)
    if abs(x-y)>tol+1e-9: bad.append((nm,round(x,4),y))
    else: ok+=1
acct={}
for k,v in led.items():
    rows=v[::-1];t=len(rows);pl=[];w=Counter()
    for r in rows: pl.append(pay(r[3],r[5]) if r[3] is not None else (D(0),D(0)));w[r[5]]+=1
    acct[k]=dict(t=t,w=w,pl=pl,u=sum((x[0] for x in pl),D(0)),s=sum((x[1] for x in pl),D(0)),rows=rows)
rnd=random.Random(424)
def boot(pairs,n=2000):
    pairs=[(float(x),float(y)) for x,y in pairs];q=[]
    for _ in range(n):
        s=rnd.choices(pairs,k=len(pairs));q.append(sum(x for x,_ in s)/sum(y for _,y in s)*100)
    return pct(q,2.5),pct(q,97.5)
def bootm(v,n=4000):
    q=[st.fmean(rnd.choices(v,k=len(v))) for _ in range(n)];return pct(q,2.5),pct(q,97.5)
def ci(nm,x,y,t): eq(nm+' lo',x[0],y[0],t);eq(nm+' hi',x[1],y[1],t)
P=[c for c in acct.values() if c['s']>0]
A=a['all'];U=sum(c['u'] for c in acct.values());S=sum(c['s'] for c in acct.values())
for nm,x in dict(picks=sum(c['t'] for c in acct.values()),accts=len(acct),w=sum(c['w']['W'] for c in acct.values()),l=sum(c['w']['L'] for c in acct.values()),p=sum(c['w']['P'] for c in acct.values()),priced=S).items(): eq('all '+nm,x,A[nm])
eq('all units',U,A['units'],.6);eq('all roi',U/S*100,A['roi'],.01);eq('all win',100*A['w']/(A['w']+A['l']),A['win'],.01);ci('all',boot([(c['u'],c['s']) for c in P],1000),A['ci'],.1)
lim={'1-19':(1,19),'20-49':(20,49),'50-99':(50,99),'100-199':(100,199),'200-399':(200,399),'400+':(400,1e9),'100+':(100,1e9),'20-99':(20,99),'300+':(300,1e9)}
for nm,(lo,hi) in lim.items():
    z=a['size'][nm];g=[c for c in acct.values() if lo<=c['t']<=hi];q=[c for c in g if c['s']>0];roi=[float(c['u']/c['s']*100) for c in q]
    for m,x in dict(accts=len(g),priced_accts=len(q),picks=sum(c['t'] for c in g),up=sum(c['u']>D('.0049') for c in q),down=sum(c['u']<D('-.0049') for c in q),ge10=sum(r>=10 for r in roi),ge5=sum(r>=5 for r in roi),le10=sum(r<=-10 for r in roi)).items(): eq(nm+' '+m,x,z[m])
    u=sum(c['u'] for c in q);s=sum(c['s'] for c in q);eq(nm+' units',u,z['units'],.35);eq(nm+' roi',u/s*100,z['roi'],.02)
    for p,y in zip((10,25,50,75,90),z['q']): eq(nm+' q%d'%p,pct(roi,p),y,.03)
    ci(nm,boot([(c['u'],c['s']) for c in q],1000),z['ci'],.25)
E=[c for c in acct.values() if c['t']>=100];h=[0]*10
for c in E:
    r=float(c['u']/c['s']*100);h[min(9,max(0,int((r+25)//5)))]+=1
for i,(x,y) in enumerate(zip(h,a['hist'])): eq('hist%d'%i,x,y)
Z=[]
for c in E:
    v=[float(x[0]) for x in c['pl'] if x[1]];Z.append(st.fmean(v)/(st.stdev(v)/len(v)**.5))
eq('z hi',sum(z>1.96 for z in Z),a['z']['gt196']);eq('z gt3',sum(z>3 for z in Z),a['z']['gt3']);eq('z lo',sum(z<-1.96 for z in Z),a['z']['lt196'])
H=[]
for c in E:
    k=c['t']//2;f=lambda q:float(sum(x[0] for x in q)/sum(x[1] for x in q)*100);H.append((f(c['pl'][:k]),f(c['pl'][k:]),c['t']))
s=sorted(H,key=lambda x:-x[0]);n=len(s);q=n//4
G=dict(q1=s[:q],q2=s[q:2*q],q3=s[2*q:n-q],q4=s[n-q:],all=s,hot10=[x for x in s if x[0]>=10],cold10=[x for x in s if x[0]<=-10],mid=[x for x in s if -10<x[0]<10])
for k,g in G.items():
    z=a['halves'][k];eq('half n '+k,len(g),z['n']);eq('h1 '+k,st.fmean(x[0] for x in g),z['h1'],.03);eq('h2 '+k,st.fmean(x[1] for x in g),z['h2'],.03);eq('up2 '+k,sum(x[1]>0 for x in g),z['up2']);ci('half '+k,bootm([x[1] for x in g]),z['ci'],.3)
eq('corr',st.correlation([x[0] for x in H],[x[1] for x in H]),a['halves']['corr'],.002)
cq=[]
for _ in range(3000):
    t=rnd.choices(H,k=len(H));cq.append(st.correlation([x[0] for x in t],[x[1] for x in t]))
ci('corr ci',(pct(cq,2.5),pct(cq,97.5)),a['halves']['corr_ci'],.012)
nl=defaultdict(lambda:[D(0),D(0)])
for k,c in acct.items():
    for r,(u,s_) in zip(c['rows'],c['pl']):
        if s_ and float(r[3])<250: nl[k][0]+=u;nl[k][1]+=s_
u=sum(x[0] for x in nl.values());s_=sum(x[1] for x in nl.values());eq('no_long n',s_,a['no_long']['picks']);eq('no_long roi',u/s_*100,a['no_long']['roi'],.02);ci('no_long',boot(nl.values(),1000),a['no_long']['ci'],.15)
def cutter(fn,box,b=600):
    g=defaultdict(lambda:defaultdict(lambda:[D(0),D(0),0,0]))
    for k,c in acct.items():
        for r,(u,s) in zip(c['rows'],c['pl']):
            if not s: continue
            z=g[fn(r)][k];z[0]+=u;z[1]+=s;z[2]+=r[5]=='W';z[3]+=r[5]!='P'
    for nm,z in box.items():
        v=g[nm].values();u=sum(x[0] for x in v);s=sum(x[1] for x in v)
        eq(nm+' n',s,z['picks']);eq(nm+' units',u,z['units'],.3);eq(nm+' accts',len(v),z['accts']);eq(nm+' win',100*sum(x[2] for x in v)/sum(x[3] for x in v),z['win'],.01);eq(nm+' roi',u/s*100,z['roi'],.02);ci(nm,boot([(x[0],x[1]) for x in v],b),z['ci'],.5 if s>5000 else 3)
def band(r):
    o=float(r[3])
    return '-201 or shorter' if o<=-201 else '-151 to -200' if o<=-151 else '-111 to -150' if o<=-111 else '-110 to -101' if o<=-101 else '-100 to +149' if o<150 else '+150 to +249' if o<250 else '+250 or longer'
cutter(band,a['price']);cutter(lambda r:r[1] if r[1] in a['sport'] else 'Other',a['sport']);cutter(lambda r:r[2] if r[2] in('Spread','Moneyline','Total') else 'Other',a['market']);cutter(lambda r:r[0][:7].replace('-',''),a['month'])
um=[]
for c in E:
    d=[date.fromisoformat(r[0]) for r in (c['rows'][0],c['rows'][-1])];um.append((float(c['u'])/((d[1]-d[0]).days+1)*30,c['t']/((d[1]-d[0]).days+1)*30))
for p,y in zip((25,50,75),a['cadence']['q']): eq('cad',pct([x[1] for x in um],p),y,.06)
for p,y in zip((10,25,50,75,90),a['cadence']['units_q']): eq('units30 q%d'%p,pct([x[0] for x in um],p),y,.02)
for f,z in a['fee'].items():
    for k,y in z.items(): eq('fee%s/%s'%(f,k),sum(x[0]*int(k)>int(f) for x in um),y)
sc=Counter();se=Counter();sp=Counter()
for k,c in acct.items():
    x=idx[k].get('src') or 'Other';sc[x]+=1;se[x]+=c['t']>=100;sp[x]+=c['t']
for x,z in a['src'].items(): eq('src '+x,sc[x],z['accts']);eq('est '+x,se[x],z['est']);eq('pk '+x,sp[x],z['picks'])
print('matching',ok,'different',len(bad));[print(b) for b in bad]
