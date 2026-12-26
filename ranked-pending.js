// This section is independent of the Covers contest. Never request picks before membership is confirmed.
(function(){
  'use strict';
  var host=document.getElementById('rankedPending');
  if(!host || !window.HWD || !HWD.pending)return;
  HWD.ready.then(function(s){
    if(!s.signed_in || !s.pro)return;
    var data, refreshing=false, selected='', expires, stale=false;
    // Quick filters. 'Profitable' also asks for 100 graded picks, so one click leaves out losing and small sample records.
    var proven=function(p){return p.cpicks>=100;};
    var SHOW=[['all','All Tracked',function(){return true;}],['established','Established 100+ Picks',proven],
      ['profitable','Profitable Only (+u)',function(p){return proven(p)&&p.cu>0;}]];
    var SORT=[['time','Start Time'],['units','Capper Units'],['roi','ROI']];
    var NOTE={all:'Every tracked account with a pick on a game that has not started.',
      established:'Only accounts with 100 or more graded picks, winning or losing.',
      profitable:'Only accounts with 100 or more graded picks that are ahead in units.'};
    var show='all',sort='time';
    function known(list,value){return list.some(function(x){return x[0]===value;});}
    (function(){
      var q=new URLSearchParams(location.search),kept={};
      try{kept=JSON.parse(localStorage.getItem('hwd_pending_view'))||{};}catch(e){}
      [q.get('show'),kept.show].some(function(v){if(known(SHOW,v)){show=v;return true;}});
      [q.get('sort'),kept.sort].some(function(v){if(known(SORT,v)){sort=v;return true;}});
    })();
    function choose(focus){
      try{localStorage.setItem('hwd_pending_view',JSON.stringify({show:show,sort:sort}));}catch(e){}
      render();
      var again=host.querySelector(focus);if(again)again.focus({preventScroll:true});
    }
    function best(key){return function(a,b){
      var x=a[key]==null?-Infinity:a[key],y=b[key]==null?-Infinity:b[key];
      return x===y?Date.parse(a.start)-Date.parse(b.start):y>x?1:-1;
    };}
    function node(tag,value){var n=document.createElement(tag); n.textContent=value;return n;}
    function render(){
      clearTimeout(expires);
      host.replaceChildren();
      if(!s.pro || !s.signed_in || (s.grade_until && Date.now()>=s.grade_until*1000)){host.hidden=true;return;}
      host.hidden=false;
      var now=Date.now(), baked=data && Date.parse(data.baked_at), expiry=baked+5400000;
      if(!baked || !Number.isFinite(baked) || baked>now+60000 || now>=expiry)data=null;
      var live=data ? data.picks.filter(function(p){
        return Date.parse(p.start)>now;
      }) : [];
      host.append(node('h2','Upcoming picks from tracked accounts'));
      var retry=node('button',refreshing?'Checking…':'Refresh picks');
      retry.type='button';retry.className='btn ghost sm';retry.disabled=refreshing;retry.onclick=load;
      if(!data){
        host.append(node('p',refreshing?'Checking availability…':'Tracked picks are temporarily unavailable. We check again every five minutes. Your full graded history is still available.'),retry);
        return;
      }
      var stamp=new Date(baked).toLocaleString();
      host.append(node('p',(data.source==='cached'||stale?'Last available snapshot · ':'Updated ')+stamp+' · Scheduled starts shown in your local time.'),
        node('p','Prices are as the handicapper posted them, so check your own book before you use one.'));
      var pass=SHOW.filter(function(x){return x[0]===show;})[0][2],rows=live.filter(pass);
      var toggles=node('div','');toggles.className='rpShow';toggles.setAttribute('role','group');toggles.setAttribute('aria-label','Which accounts to show');
      SHOW.forEach(function(x){
        var b=node('button',x[1]+' '),n=live.filter(function(p){return x[2](p)&&(!selected||p.league===selected);}).length;
        b.type='button';b.setAttribute('data-show',x[0]);b.setAttribute('aria-pressed',String(show===x[0]));b.append(node('b',n.toLocaleString('en-US')));
        b.onclick=function(){show=x[0];choose('[data-show='+x[0]+']');};
        toggles.append(b);
      });
      var note=node('p',NOTE[show]);note.className='muted small';note.setAttribute('aria-live','polite');
      if(live.length)host.append(toggles,note);
      var filters=node('select','');filters.setAttribute('aria-label','Filter upcoming picks by sport');
      filters.add(new Option('All sports ('+rows.length+')',''));
      Array.from(new Set(rows.map(function(p){return p.league;}))).sort().forEach(function(k){filters.add(new Option(k,k));});
      // Do not substitute unrelated leagues when the last matching game starts.
      var emptySelection=selected && !rows.some(function(p){return p.league===selected;});
      if(emptySelection)filters.add(new Option(selected+' (0)',selected));
      filters.value=selected;
      filters.onchange=function(){selected=filters.value;choose('select');};
      var order=node('select','');order.setAttribute('data-sort','');order.setAttribute('aria-label','Sort upcoming picks');
      SORT.forEach(function(x){order.add(new Option('Sort by '+x[1],x[0]));});
      order.value=sort;order.onchange=function(){sort=order.value;choose('[data-sort]');};
      retry.setAttribute('data-refresh','');
      var bar=node('div','');bar.className='rpBar';
      if(live.length||selected)bar.append(filters,order);
      bar.append(retry);host.append(bar);
      if(emptySelection)host.append(node('p','No upcoming '+selected+' picks. Choose All sports to see other leagues.'));
      else if(live.length&&!rows.length)host.append(node('p','No upcoming picks from these accounts right now. Choose All Tracked to see every pick.'));
      else if(!rows.length)host.append(node('p','No upcoming picks in this snapshot. Check back after the next update.'));
      rows.sort(sort==='time'?function(a,b){return Date.parse(a.start)-Date.parse(b.start);}:best(sort==='units'?'cu':'croi'));
      rows.forEach(function(p){
        if(selected&&p.league!==selected)return;
        var item=node('article',''),a=node('a',p.name||'View graded record');
        if(/^[a-z0-9-]{1,80}$/.test(p.u||''))a.href='handicappers/'+p.u+'/';
        else if(/^[a-f0-9]{10}$/.test(p.id))a.href='handicappers/'+p.id+'.html';
        var rec=p.cpicks>0?p.cw+'-'+p.cl+(p.cp?'-'+p.cp:'')+' · '+p.cpicks.toLocaleString('en-US')+' graded'+(p.cu!=null?' · '+(p.cu>0?'+':'')+p.cu.toFixed(2)+' units':'')+(p.croi!=null?' · '+(p.croi>0?'+':'')+p.croi.toFixed(2)+'% ROI':''):'No graded picks yet';
        item.append(node('small',p.league+' · '+new Date(p.start).toLocaleString()),node('b',p.matchup),node('span',p.selection+(p.odds!=null?' · '+(p.odds>0?'+':'')+p.odds:'')+(p.units!=null?' · '+p.units+(p.units===1?' unit':' units'):'')),a,node('small',rec+(p.cpicks>0&&!proven(p)?' · small sample':'')));
        host.append(item);
      });
      expires=setTimeout(render,Math.max(1,Math.min(expiry,live.reduce(function(t,p){return Math.min(t,Date.parse(p.start));},expiry))-now+5));
    }
    function load(){
      if(refreshing||!s.pro)return;
      refreshing=true;render();
      HWD._pending=null;
      Promise.resolve().then(function(){return HWD.pending();}).then(function(feed){
        if(!feed || !Array.isArray(feed.picks))throw new Error('invalid snapshot');
        data=feed;stale=false;
      }).catch(function(){data=null;stale=true;}).then(function(){refreshing=false;render();});
    }
    window.addEventListener('pagehide',function(){data=null;host.replaceChildren();host.hidden=true;});
    load();
    setInterval(function(){if(!document.hidden)load();},300000);
    document.addEventListener('visibilitychange',function(){if(!document.hidden){render();load();}});
    window.addEventListener('pageshow',function(e){if(e.persisted){data=null;render();load();}});
  });
})();
