// Public snapshots only. Sport splits and rolling periods are separate datasets.
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const period = el('period'), league = el('league'), order = el('order');
  const get = async file => {
    const response = await fetch('data/' + file + '.json', {cache:'no-cache'});
    if (!response.ok) throw Error(file);
    return response.json();
  };
  function node(tag, text, cls) {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function delta(v, percent = false) {
    if (!Number.isFinite(v)) return node('span','—');
    return node('strong',(v>0?'+':'') + v.toFixed(percent?1:2) + (percent?'%':''),v<0?'loss':v>0?'gain':'');
  }
  function trend(points, i) {
    const wrap = node('span','—','graph');
    wrap.title = 'Overall cumulative units';
    if (!points || points.length < 2 || !points.every(Number.isFinite)) return wrap;
    const low = Math.min(...points), range = Math.max(...points)-low || 1;
    const path = points.map((n,j) => [j*80/(points.length-1),28-26*(n-low)/range].join(',')).join(' ');
    wrap.classList.add(points.at(-1)<0?'loss':'gain');
    wrap.innerHTML = `<svg viewBox="0 0 80 31" aria-hidden="true"><defs><linearGradient id="area${i}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".4"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs><polygon fill="url(#area${i})" points="0,31 ${path} 80,31"/><polyline points="${path}" fill="none" stroke="currentColor" stroke-width="2"/></svg>`;
    return wrap;
  }
  function metric(r) {
    if (league.value) {
      const split = r.bs?.[league.value];
      if (!split) return;
      const [picks,units,roi,win_pct,record] = split;
      return {picks,units,roi,win_pct,record,w:Number(record.split('-')[0])};
    }
    const x = period.value==='all'?r:r[period.value];
    if (x) return {...x,units:period.value==='all'?x.units:x.net,record:[x.w,x.l,x.p].join('-')};
  }
  function render(records) {
    const min = league.value?10:({all:100,r30:10,r7:5})[period.value];
    const key = order.value;
    const ranked = records.map(r=>({r,x:metric(r)})).filter(({x})=>x && x.picks>=min)
      .sort((a,b)=>(Number.isFinite(b.x[key])?b.x[key]:-Infinity)-(Number.isFinite(a.x[key])?a.x[key]:-Infinity));
    const list = el('standings');
    list.replaceChildren();
    el('windows').querySelectorAll('button').forEach(btn=>btn.setAttribute('aria-pressed',btn.value===period.value));
    if (!ranked.length) list.append(node('p','No records with '+min+' graded picks in this view.'));
    ranked.slice(0,6).forEach(({r,x},i)=>{
      const a = node(r.profile?'a':'div',null,'line entry');
      if (r.profile) a.href='handicappers/'+encodeURIComponent(r.id)+'.html';
      const name = node('span',null,'player');
      const title = r.name || '#'+r.id.slice(0,6).toUpperCase();
      name.append(node('b',title),node('small',min===100?'Established':x.picks+' picks'));
      a.title = title+' · '+x.picks+' graded picks';
      a.append(node('b',i+1),name,node('span',x.record),node('span',Number.isFinite(x.win_pct)?x.win_pct.toFixed(1)+'%':'—'),delta(x.units),delta(x.roi,true),trend(r.spark,i),node('span',r.profile?'View profile  →':'','visit'));
      list.append(a);
    });
  }
  get('index').then(({meta,cappers})=>{
    const pro = meta.pro;
    if (pro?.pending_feed && Number.isFinite(pro.pending_count)) {
      el('pendingSummary').textContent = pro.pending_count.toLocaleString('en-US') +
        ' eligible picks from tracked accounts at the last update. Sign in with Watchdog Pro for current availability across all sports.';
    }
    el('graded').textContent=meta.graded_picks.toLocaleString('en-US');
    el('est').textContent=meta.established.toLocaleString('en-US');
    const sports = new Set(cappers.flatMap(r=>Object.keys(r.bs||{})));
    [...sports].sort().forEach(s=>league.add(new Option(s,s)));
    league.title='Season-independent sport totals · minimum 10 graded picks';
    period.title='Rolling periods use all sports';
    league.onchange=()=>{period.value='all';render(cappers)};
    period.onchange=()=>{league.value='';render(cappers)};
    order.onchange=()=>render(cappers);
    el('windows').onclick=e=>{
      if (!e.target.matches('button')) return;
      period.value=e.target.value;
      period.onchange();
    };
    render(cappers);
  }).catch(()=>{el('standings').firstElementChild?.setAttribute('href','cappers.html')});
  function sport(s) {
    const badge=node('i',null,'ball '+s);
    badge.setAttribute('aria-hidden','true');
    return badge;
  }
  // These links describe coverage, never the existence of an open bet.
  for (const s of ['NFL','NBA','MLB']) {
    const a=node('a',null,'match');
    a.href='pricing.html';
    a.dataset.pending='';
    a.append(sport(s),node('b',s),node('small','Pending picks'),node('i',null,'pad'));
    el('leagues').append(a);
  }
  const pendingLinks = document.querySelectorAll('[data-pending]');
  pendingLinks.forEach(a=>{
    a.onclick=e=>{
      if (!el('pendingAccess').showModal) return;
      e.preventDefault();
      el('navtoggle').checked=false;
      el('pendingAccess').showModal();
    };
  });
  window.HWD?.ready.then(state=>{
    el('lockState').textContent=state.pro?'(included)':'(locked)';
    if (!state.pro || !state.signed_in) return;
    pendingLinks.forEach(a=>{
      a.href='top-picks.html#rankedPending';
      a.onclick=null;
    });
    document.querySelector('.suite').classList.add('member');
    document.querySelector('.suite p').textContent='Your Pro access is active.';
    document.querySelectorAll('.arena [data-pro-entry]').forEach(a=>a.href='dashboard.html');
    const cta=document.querySelector('.actions .gold');
    cta.lastChild.textContent='Open dashboard';
  });
  get('sample').then(({ledger})=>{
    const rows=ledger.filter(r=>Number.isFinite(r.pl)).sort((a,b)=>b.d.localeCompare(a.d)).slice(0,3);
    if (!rows.length) return;
    el('gradedRows').replaceChildren();
    for (const row of rows) {
      const a=node('a',null,'match');
      a.href='#sample';
      a.title=[row.d,row.m,row.pk].join(' · ');
      const units=delta(row.pl);
      units.append(' units');
      a.append(sport(row.sp),node('b',row.sp),node('span',row.m),units);
      el('gradedRows').append(a);
    }
  }).catch(()=>{}); // The link to the full results remains available.
})();
