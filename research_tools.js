(() => {
'use strict';
const M=ResearchMath, root=document.querySelector('#lab');
const usd=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
const money=x=>usd.format(Number(x.toPrecision(14))||0);
const pct=x=>(x*100).toFixed(2)+'%';
const number=x=>x==null?'n/a':Number(x).toFixed(2);
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const link=(url,label)=>'<a href="'+url+'">'+label+' →</a>';
const cash=['Amount risked ($)',50,.01], bank=['Starting funds ($)',500,.01,10000000];
const odds=['American odds',-110,-100000,100000,1];
const tools={
 value:['Expected value','How much does your probability estimate matter?',
 [cash,odds,['Your win estimate (%)',54,0,100]],
 'For a win or loss with no push, multiply stake by (win probability × decimal odds − 1). A small error in your estimate can reverse the sign. Expected value is a long-run average, never a promised payout. '+link('../learn/break-even-win-rate.html','Break-even math'),
 ([s,o,q])=>{
   const p=q/100,r=M.ev(s,o,p);
   return [['Expected net per bet',money(r.net)],['Break-even rate',pct(r.threshold)],['Win profit',money(r.win)],['Loss',money(-s)],
    bars('Sensitivity to your estimate',[-.02,0,.02].map(d=>Math.max(0,Math.min(1,p+d))).filter((v,i,a)=>a.indexOf(v)===i).map(v=>[pct(v),M.ev(s,o,v).net]))];
 }],
 exposure:['Bankroll risk','What if all open bets lose together?',
 [bank,['Risk per bet ($)',25,.01],['Open bets',5,1,10000,1]],
 'Stress test for simultaneous fixed stakes without credit or hedging. Exposure equals stake times count. Correlated losses can occur together. This measures the downside, not its probability. Keep essential and borrowed funds out of play. '+link('../learn/variance-and-risk.html','Risk and limits'),
 ([b,s,n])=>{
   const r=M.risk(b,s,n);
   return [['Total exposed',money(r.loss)],['Share of funds',pct(r.share)],[r.balance<0?'Funding shortfall':'Left if all lose',money(Math.abs(r.balance))],['One stake',pct(s/b)],
   bars('Funds and exposure',[['Starting funds',b],['At risk',r.loss]])+(r.balance<0?'<p>Exposure exceeds available funds. This scenario cannot be funded.</p>':'')];
 }],
 evidence:['Statistical significance','Could this record arise at the break-even rate?',
 [['Wins',58,0,10000,1],['Losses',42,0,10000,1],odds],
 'Exclude pushes. Assume independent decisions at one price with constant win probability. The one-sided exact binomial p-value is the probability of at least this many wins at break-even. It does not measure skill. The two-sided 95% Wilson interval estimates the win rate. Correlation, varying prices and selecting winners after the fact undermine this test. '+link('../learn/sample-size.html#practice','Selection bias')+' · '+link('https://itl.nist.gov/div898/handbook/eda/section3/eda366i.htm','NIST binomial')+' · '+link('https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm','Wilson interval'),
 ([w,l,o])=>{
   const p=1/M.decimal(o), r=M.stats(w,l,p);
   return [['One-sided p-value',r.tail<.0001?'&lt; 0.0001':r.tail.toFixed(4)],['Win rate',pct(r.rate)],['Break-even rate',pct(p)],['95% Wilson interval',pct(r.low)+' to '+pct(r.high)],
   '<div class="axis" role="img" aria-label="Win rate interval and break-even marker"><i style="left:'+100*r.low+'%;width:'+100*(r.high-r.low)+'%"></i><b style="left:'+p*100+'%"></b></div><small>0 to 100% win rate · Green interval · Gold break-even mark</small>'];
 }],
 drawdown:['Streaks and drawdown','How deep was the biggest decline?',
 [bank,['Net results in order ($)','20, -15, -30, 10, 0, -25, 60']],
 'Enter up to 500 signed profits or losses separated by commas or spaces. Exclude deposits, withdrawals and returned stakes. Zero counts as a push and leaves a streak unchanged. Each drop is measured from the previous high, including starting funds. Maximum dollar and percentage drops can occur at different times. '+link('../learn/variance-and-risk.html','Drawdown example'),
 ([b,raw])=>{
   const terms=raw.trim().split(/\s*,\s*|\s+/);
   if (terms.length>500 || terms.some(x=>!/^[-+]?\d+(\.\d{1,2})?$/.test(x)||Math.abs(Number(x))>1000000)) throw Error('Use 1 to 500 results up to $1 million each with at most two decimal places. Omit thousands separators.');
   const r=M.path(b,terms.map(Number)),a=r.points,lo=Math.min(...a),hi=Math.max(...a);
   const line=a.map((v,i)=>400*i/(a.length-1)+','+(hi===lo?60:110-100*(v-lo)/(hi-lo))).join(' ');
   return [['Maximum drawdown',money(r.worst)],['Largest decline',pct(r.dip)],['Longest losing run',r.longest+' bets'],['Ending balance',money(r.balance)],
   '<svg viewBox="0 0 400 120" role="img" aria-label="Balance from '+money(b)+' to '+money(r.balance)+'"><polyline fill="none" stroke="var(--accent2)" stroke-width="2.5" points="'+line+'"/></svg><small>Start → '+terms.length+' results · Low '+money(lo)+' · High '+money(hi)+'</small>'];
 }],
 fees:['Subscription profit','What remains after the subscription?',
 [['Net units before fees',3.5,-100000,100000],['Value per unit ($)',50,.01],['Total fees ($)',100]],
 'Use the same period for fees and results. Multiply net units by a constant unit value and subtract fees. Include losing plays and prices actually available. Break-even units equal fees divided by unit value. '+link('../#calculator','Compare with tracked accounts over 30 days'),
 ([u,v,f])=>{
   const r=M.fees(u,v,f);
   return [['After fees',money(r.net)],['Before fees',money(r.gross)],['Break-even units (approx.)',number(r.required)],['Fees',money(f)],bars('Profit impact',[['Before fees',r.gross],['After fees',r.net]])];
 }],
 prices:['Sportsbook prices','Which quote pays more for the same bet?',
 [cash,['Book A odds',-110,...odds.slice(2)],['Book B odds',-105,...odds.slice(2)]],
 'Enter current American prices for the same side, line and settlement rules. Quotes are manual. Positive odds show profit per $100 risked. Negative odds show the risk to win $100. Implied rates equal 1 divided by decimal odds, without adjusting for margin. Both bets lose the stake on a loss. Excludes promotions, commissions, taxes and limits. '+link('../sportsbooks/comparison/','Compare operator policies'),
 ([s,a,b])=>{
   const {x,y,difference}=M.prices(a,b,s);
   return [['Better payout',x===y?'Equal':x>y?'Book A':'Book B'],['Difference if won',money(difference)],['A · implied rate',pct(1/x)],['B · implied rate',pct(1/y)],
   bars('Profit on a win',[['A · '+x.toFixed(4),s*(x-1)],['B · '+y.toFixed(4),s*(y-1)]])];
 }],
 history:['Record comparison','Compare reported results across time',[],
 'Public grading summaries. The 7-day and 30-day windows overlap and are included in the full record. Different start dates, prices and sample sizes limit comparisons. A dash means no reported result. Past performance cannot predict future returns. '+link('../how-we-grade.html','Grading')+' · '+link('../compare.html','Custom dates and charts with Pro')]
};
function bars(title,rows,fmt=money) {
 const max=Math.max(.01,...rows.map(r=>Math.abs(r[1])));
 return '<div class="chart"><strong>'+title+'</strong>'+rows.map(([label,v])=>'<div><span>'+label+'</span><i><b style="width:'+50*Math.abs(v)/max+'%;'+(v<0?'right:50%;background:var(--loss)':'left:50%')+'"></b></i><span>'+fmt(v)+'</span></div>').join('')+'</div>';
}
let cache;
async function historyView(form,out) {
  out.textContent='Loading public records…';
  try {
    if (!cache) {
      const response=await fetch('../data/index.json');
      if (!response.ok) throw Error();
      const d=await response.json();
      const records=d.cappers.filter(r=>r.picks>0 && r.name).sort((a,b)=>b.picks-a.picks);
      if(records.length<2) throw Error();
      cache={records,date:d.meta.built_at};
    }
    const {records,date}=cache;
    const label=r=>r.name+' · '+(r.src||'Public')+' · '+r.id;
    form.innerHTML=['A','B'].map(k=>'<label>Find account '+k+'<input type="search" placeholder="Filter by name or source"></label><label>Account '+k+'<select></select></label>').join('')+'<small>First 50 matches by graded volume. Search to narrow the list. Public data as of '+esc(date.replace('T',' ').replace('+00:00',' UTC'))+'</small>';
    const picks=[...form.querySelectorAll('select')];
    function draw(){
      const selected=picks.map(s=>records.find(r=>r.id===s.value));
      if(selected.includes(undefined)){out.textContent='No match. Try a shorter name.';return;}
      if(selected[0]===selected[1]){out.textContent='Choose two different accounts.';return;}
      const chart=[];
      out.innerHTML=selected.map((row,i)=>{
        const letter=i?'B':'A';
        return '<h3>'+letter+' · '+esc(row.name)+'</h3><small>'+esc(row.first_pick)+' to '+esc(row.last_pick)+'</small><table><thead><tr><th>Period</th><th>W-L-P</th><th>Units</th><th>ROI</th></tr></thead><tbody>'+
          [['7 days',row.r7],['30 days',row.r30],['All',row]].map(([period,r])=>{
            if (!r?.picks) return '<tr><th>'+period+'</th><td colspan="3">n/a</td></tr>';
            const net=r.net??r.units;
            if (net!=null) chart.push([letter+' · '+period,net]);
            return '<tr><th>'+period+'</th><td>'+[r.w,r.l,r.p].join('-')+'</td><td>'+number(net)+'</td><td>'+(r.roi==null?'n/a':number(r.roi)+'%')+'</td></tr>';
          }).join('')+'</tbody></table>';
      }).join('')+bars('Net units by window',chart,x=>number(x));
    }
    form.querySelectorAll('input').forEach((input,i)=>{
      function choose(){
        const q=input.value.trim().toLowerCase();
        const list=records.filter(r=>label(r).toLowerCase().includes(q)).slice(0,50);
        picks[i].replaceChildren(...list.map(r=>new Option(label(r),r.id)));
        if(!q && i) picks[i].selectedIndex=1;
      }
      choose();
      input.oninput=()=>{choose();draw();};
      picks[i].onchange=draw;
    });
    draw();
  } catch {
    out.innerHTML='Records unavailable. <button type="button">Retry</button>';
    out.querySelector('button').onclick=()=>historyView(form,out);
  }
}
const nav=root.querySelector('nav'), panel=root.querySelector('section');
nav.innerHTML=Object.entries(tools).map(([key,[label]])=>'<a href="#'+key+'">'+label+'</a>').join('');
const saved={};
const proHints={
  value:'Test those edges against real tracked histories: Watchdog Pro unlocks complete graded pick logs, posted odds and the live Betting Board across 6,000+ handicappers ($49.99/mo or $499 lifetime).',
  exposure:'Check which tracked handicappers actually hold up over hundreds of picks before risking a bankroll. Watchdog Pro opens full graded logs, drawdown splits and live pending picks.',
  evidence:'Separate hot streaks from established records: Watchdog Pro opens every pick behind 6,000+ tracked records, with filters by sport, odds range and date.',
  drawdown:'Every Watchdog Pro profile and dashboard tracks cumulative net units, max drawdown and month-by-month consistency across full pick histories.',
  fees:'A single $200/month tout takes +4 units at $50/unit just to break even. Watchdog Pro gives you 6,000+ independently graded records and the live Betting Board for $49.99/month or $499 lifetime.',
  prices:'See the exact posted odds and timing behind every tracked pick, plus live pregame picks on tonight’s slate, with Watchdog Pro.',
  history:'Compare up to four tracked handicappers side by side with head-to-head splits, custom date windows, and live pending picks in Watchdog Pro.'
};
function show(){
  const slug=location.hash.slice(1);
  const key=Object.hasOwn(tools,slug)?slug:'value';
  const [title,question,fields,note,calc]=tools[key];
  for(const a of nav.children) a.setAttribute('aria-current',a.hash==='#'+key?'page':'false');
  panel.innerHTML='<h2>'+question+'</h2><div class="work"><div class="params"></div><div class="results" aria-live="polite"></div></div><div class="method"><strong>How to read this</strong><p>'+note+'</p></div>'+
    '<div class="method" style="margin-top:14px;border-left:3px solid var(--pro,#2ea0ff);padding-left:14px"><strong>Put this math to work with Watchdog Pro</strong><p>'+proHints[key]+'</p>'+
    '<p style="display:flex;flex-wrap:wrap;gap:10px;margin:10px 0 0"><a class="btn sm pro" data-offer="research_tools_'+key+'" data-pro-entry href="../pricing.html">Unlock Watchdog Pro, $49.99/mo</a><a class="btn sm ghost" data-offer="research_tools_board_'+key+'" href="../betting-board.html">Preview the live betting board</a></p></div>';
  const form=panel.querySelector('.params'),out=panel.querySelector('.results');
  if(key==='history') return historyView(form,out);
  form.innerHTML=fields.map(([label,value,min=0,max=1000000,step=.01])=>
    '<label>'+label+(typeof value==='string'?'<textarea rows="4" maxlength="8500">'+value+'</textarea>':'<input required type="number" value="'+value+'" step="'+step+'" min="'+min+'" max="'+max+'">')+'</label>').join('')+
    '<button type="button">Reset example</button><small>Illustrative inputs · USD · Calculated on this device</small>';
  const inputs=[...form.querySelectorAll('input,textarea')];
  function render(){
    saved[key]=inputs.map(el=>el.value);
    try{
      const values=inputs.map((el,i)=>{
        if(el.tagName==='TEXTAREA') return el.value;
        if(!el.validity.valid) throw Error(fields[i][0]+': '+el.validationMessage);
        return el.valueAsNumber;
      });
      const results=calc(values),chart=results.pop();
      out.innerHTML='<dl>'+results.map(([label,value])=>'<div class="'+(String(value).startsWith('-$')?'negative':'')+'"><dt>'+label+'</dt><dd>'+value+'</dd></div>').join('')+'</dl>'+chart;
    } catch(e){out.textContent=e.message;}
  }
  if(saved[key]) inputs.forEach((el,i)=>el.value=saved[key][i]);
  form.oninput=render;
  form.querySelector('button').onclick=()=>{inputs.forEach((el,i)=>el.value=fields[i][1]);render();};
  render();
}
window.addEventListener('hashchange',show);
show();
})();
