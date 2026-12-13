"""Independent numeric references, offline only. Run at repository root."""
import json
import math
import subprocess
from scipy.stats import binom, binomtest

cases = [(w,n-w,p) for n in (1,10,100,789,10000)
         for p in (.001,.25,.5,11/21,.999)
         for w in sorted({0,1,n//2,round(n*p),n-1,n})]
js = """
const assert=require('node:assert/strict'), m=require('./research_math.js');
assert.throws(()=>m.decimal(-99));
assert.throws(()=>m.stats(0,0,.5));
assert.throws(()=>m.stats(10000,1,.5));
assert.throws(()=>m.path(10,[-11]));
assert.equal(m.ev(100,150,.4).net,0);
assert.equal(m.ev(100,-200,1).net,50);
assert.equal(m.ev(100,-100,0).net,-100);
assert.equal(m.prices(100,-100,12).difference,0);
assert.equal(m.prices(150,-200,40).difference,40);
assert.equal(m.risk(.30,.10,3).balance,0);
assert.equal(m.fees(.1,.1,.01).net,0);
assert.deepEqual(m.risk(500,25,30),{loss:750,share:1.5,balance:-250});
assert.deepEqual(m.fees(-1.5,50,100),{gross:-75,net:-175,required:2});
const path=m.path(100,[-50,0,-10,160,-90]);
assert.equal(path.longest,2);
assert.equal(path.dip,.6);
assert.equal(path.worst,90);
assert.equal(m.path(.3,[-.1,-.2]).balance,0);
assert.equal(m.path(50,[0,0]).dip,0);
console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8')).map(a=>m.stats(...a))));
"""
results=json.loads(subprocess.check_output(['node','-e',js],input=json.dumps(cases).encode()))
for (w,l,p), row in zip(cases, results, strict=True):
    expected = binom.sf(w-1,w+l,p)
    bounds = binomtest(w,w+l).proportion_ci(method='wilson')
    for actual, target in zip([row['tail'],row['low'],row['high']], [expected,*bounds]):
        assert math.isclose(actual,target,abs_tol=2e-12,rel_tol=1e-10), (w,l,p,actual,target)
print(len(cases),'statistical cases and deterministic financial checks passed')
