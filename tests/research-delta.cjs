const L=require('../pro-lib.js'),assert=require('node:assert/strict');
const base={d:'2026-12-10',sp:'NFL',m:'Away @ Home',f:'20-21'};
const a={...base,pk:'Away +3',mk:'Spread',r:'W'},ml={...base,pk:'Away',mk:'Moneyline',r:'L'},b={...base,pk:'Home -3',mk:'Spread',r:'L'};
for(const log of [[a],[a,ml],[ml,a]]) {
 const x=L.headToHead(log,[b],'');
 assert.deepEqual([x.shared,x.split,x.aWon,x.bWon],[1,1,1,0]);
}
for (const mk of ['Moneyline','First half spread','First half moneyline','Run line']) assert.equal(L.headToHead([{...a,mk}],[b],'').shared,0);
assert.equal(L.headToHead([a,{...a,pk:'Away +1',r:'P'}],[b],'').shared,0);
assert.equal(L.headToHead([a],[{...b,f:'21-20'}],'').shared,0);
assert.equal(L.headToHead([a],[{...b,r:'W'}],'').bothWon,1);
assert.equal(L.headToHead([{...a,r:'L'}],[b],'').bothLost,1);
assert.equal(L.headToHead([{...a,r:'P'}],[b],'').pushed,1);
const src=require('fs').readFileSync(require.resolve('../dashboard.js'),'utf8');
const search=src.split('\n').find(s=>s.includes('var search = p.full')||s.includes('var search = (p.full'));
let aState={picks:15,pq:''},p={full:true},logRows=Array(32),find='',esc=x=>x;
function shown(a){return eval(search+'; Boolean(search)')}
assert.ok(shown(aState)); aState.picks+=30;assert.ok(shown(aState));
console.log('Comparison isolation, ordering, outcomes and expanded search passed')
