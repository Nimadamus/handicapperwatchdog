// Public snapshots only. Sport splits and rolling periods are separate datasets.
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  // The period buttons (#windows) are the one ranking period control.
  const period = {id:'period', value:'all', options:[{value:'all'},{value:'r30'},{value:'r7'}]};
  const league = el('league'), order = el('order');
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
    wrap.setAttribute('role','img');
    wrap.setAttribute('aria-label','All-time cumulative units, from '+points[0]+' to '+points.at(-1)+', low '+low+', high '+Math.max(...points));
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
    const min = league.value?30:({all:100,r30:10,r7:5})[period.value];
    el('criteria').textContent = 'Minimum '+min+' graded picks · Trends show all-time units. Sport and rolling filters apply separately.';
    const key = order.value;
    const ranked = records.map(r=>({r,x:metric(r)})).filter(({x})=>x && x.picks>=min)
      .sort((a,b)=>(Number.isFinite(b.x[key])?b.x[key]:-Infinity)-(Number.isFinite(a.x[key])?a.x[key]:-Infinity));
    const trendLabel = document.querySelector('.headings span:last-child');
    trendLabel.textContent = league.value || period.value !== 'all' ? 'All-time trend' : 'Trend';
    const full = document.querySelector('.scoreTitle a');
    const params = new URLSearchParams();
    if (league.value) params.set('sport',league.value);
    else if (period.value !== 'all') params.set('t',period.value);
    if (order.value !== 'units') params.set('sort',order.value);
    full.href = 'cappers.html' + (params.size ? '?' + params : '');
    full.textContent = league.value ? 'Sport leaders ↗' : 'Full standings ↗';
    const list = el('standings');
    list.replaceChildren();
    el('windows').querySelectorAll('button').forEach(btn=>btn.setAttribute('aria-pressed',btn.value===period.value));
    if (!ranked.length) list.append(node('p','No records with '+min+' graded picks in this view.'));
    ranked.slice(0,6).forEach(({r,x},i)=>{
      const a = node(r.profile?'a':'div',null,'line entry');
      if (r.profile) a.href='handicappers/'+(r.u?r.u+'/':encodeURIComponent(r.id)+'.html');
      const name = node('span',null,'player');
      const title = r.name || '#'+r.id.slice(0,6).toUpperCase();
      const avatar = node('span',Array.from(title.replace(/^[@#]/,'')).slice(0,2).join('').toUpperCase(),'avatar');
      avatar.setAttribute('aria-hidden','true');
      // Keep the same profile color when filters or rankings change.
      const hue = parseInt(r.id.slice(0,4),16) % 360;
      if (Number.isFinite(hue)) avatar.style.setProperty('--hue', hue);
      name.append(avatar,node('b',title),node('small',min===100?'Established':x.picks+' picks'));
      a.setAttribute('aria-label', [
        'Rank '+(i+1), title, x.record+' wins, losses and pushes',
        Number.isFinite(x.win_pct) ? x.win_pct+'% wins' : '',
        Number.isFinite(x.units) ? x.units+' units' : '',
        Number.isFinite(x.roi) ? x.roi+'% ROI' : '',
        r.profile ? 'View profile' : ''
      ].filter(Boolean).join(', '));
      a.title = title+' · '+x.picks+' graded picks';
      const chart = trend(r.spark,i);
      if (chart.hasAttribute('aria-label')) a.setAttribute('aria-description',chart.getAttribute('aria-label'));
      a.append(node('b',i+1),name,node('span',x.record),node('span',Number.isFinite(x.win_pct)?x.win_pct.toFixed(1)+'%':'—'),delta(x.units),delta(x.roi,true),chart,node('span',r.profile?'View profile  →':'','visit'));
      list.append(a);
    });
  }
  const filters = document.querySelectorAll('.arena .controls button,.arena .controls select');
  function refreshBoard() {
    filters.forEach(control=>control.disabled=true);
    get('index').then(({meta,cappers})=>{
      if (!meta || !Array.isArray(cappers)) throw Error('Incomplete snapshot');

      const count = v => Number.isFinite(v) ? v.toLocaleString('en-US') : '—';
      el('est').textContent=count(meta.established);
      const lv = meta.live || {};
      const setN = (id, v) => { el(id).textContent = count(v); };
      setN('graded',lv.graded_picks ?? meta.graded_picks);
      setN('hwdMonitored', lv.accounts_monitored ?? meta.monitored);
      setN('hwdWithRecord', lv.with_record ?? meta.tracked);
      setN('hwdPostsCaptured', lv.posts_captured);
      setN('hwdUpcomingPicks', lv.pending_picks ?? meta.pro?.pending_count);
      setN('hwdPlatforms', lv.platforms ?? lv.sources?.length ?? meta.by_platform?.length);
      if (Array.isArray(lv.sources) && lv.sources.length) {
        const counts = el('sourceCounts');
        counts.replaceChildren();
        for (const src of lv.sources) {
          if (!src?.label) continue;
          const tile = node('div');
          tile.append(node('b',src.label),node('span',count(src.accounts_monitored)+' monitored'),
            node('span',count(src.graded_picks)+' graded'),node('span',count(src.pending_picks)+' pending'));
          counts.append(tile);
        }
        document.querySelector('.hwd-src-pills').hidden=counts.childElementCount > 0;
      }
      const sports = new Set(cappers.flatMap(r=>Object.keys(r.bs||{}).filter(sp=>r.bs[sp][0]>=30)));
      league.length=1;
      [...sports].sort().forEach(s=>league.add(new Option(s,s)));
      league.title='Sport rankings · minimum 30 graded picks';
      period.title='Rolling periods use all sports';
      // Restore the preview on Back without adding a navigation step per change.
      const saved = history.state?.watchdogPreview;
      if (saved) {
        for (const control of [league,period,order]) {
          const value = saved[control.id];
          if (Array.from(control.options).some(o=>o.value===value)) control.value=value;
        }
      }
      function updatePreview(){
        render(cappers);
        const watchdogPreview={league:league.value,period:period.value,order:order.value};
        history.replaceState({...history.state,watchdogPreview},'');
      }
      league.onchange=()=>{period.value='all';updatePreview()};
      period.onchange=()=>{league.value='';updatePreview()};
      order.onchange=updatePreview;
      el('windows').onclick=e=>{
        if (!e.target.matches('button')) return;
        period.value=e.target.value;
        period.onchange();
      };
      render(cappers);
      filters.forEach(control=>control.disabled=false);
    }).catch(()=>{
      document.querySelectorAll('.strip b,#est').forEach(n=>n.textContent='—');
      const retry=node('button','Try again');
      retry.type='button';
      retry.onclick=()=>{retry.disabled=true;retry.textContent='Loading…';refreshBoard()};
      const message=node('p','Rankings could not load. ');
      message.append(retry);
      el('standings').replaceChildren(message);
    });
  }
  function revealAnchor() {
    const fold = document.getElementById(location.hash.slice(1))?.closest('details.fold');
    if (fold && !fold.open) {
      fold.open = true;
      fold.scrollIntoView();
    }
  }
  revealAnchor();
  window.addEventListener('hashchange',revealAnchor);
  refreshBoard();
  window.HWD?.ready.then(state=>{
    if (state.signed_in) document.querySelector('#sitenav .mobonly').textContent='Account';
    if (!state.pro || !state.signed_in) return;
    document.querySelector('.cost').textContent='Your Pro access is active';
    document.querySelector('.offer .ice').firstChild.textContent='Open the betting board ';
    document.querySelector('.showcase').setAttribute('aria-label','Open the betting board');
    document.querySelector('.offer li span').textContent='View pending picks';
    document.querySelectorAll('.arena [data-pro-entry]').forEach(a=>a.href='betting-board.html');
  });
})();
