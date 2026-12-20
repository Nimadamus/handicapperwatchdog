// This section is independent of the Covers contest. Never request picks before membership is confirmed.
(function(){
  'use strict';
  var host=document.getElementById('rankedPending');
  if(!host || !window.HWD || !HWD.pending)return;
  HWD.ready.then(function(s){
    if(!s.signed_in || !s.pro)return;
    var data, refreshing=false, selected='', expires, stale=false;
    function node(tag,value){var n=document.createElement(tag); n.textContent=value;return n;}
    function render(){
      clearTimeout(expires);
      host.replaceChildren();
      if(!s.pro || !s.signed_in || (s.grade_until && Date.now()>=s.grade_until*1000)){host.hidden=true;return;}
      host.hidden=false;
      var now=Date.now(), baked=data && Date.parse(data.baked_at), expiry=baked+5400000;
      if(!baked || !Number.isFinite(baked) || baked>now+60000 || now>=expiry)data=null;
      var rows=data ? data.picks.filter(function(p){
        var posted=Date.parse(p.posted_at), until=Date.parse(p.start);
        return p.verified===true && p.cpicks>=100 && ['established','developing'].includes(p.tier) &&
          posted<=now && now-posted<129600000 && until>now;
      }) : [];
      rows.forEach(function(p){expiry=Math.min(expiry,Date.parse(p.posted_at)+129600000);});
      host.append(node('h2','Upcoming picks from tracked accounts'));
      var retry=node('button',refreshing?'Checking…':'Refresh picks');
      retry.type='button';retry.className='btn ghost sm';retry.disabled=refreshing;retry.onclick=load;
      if(!data){
        host.append(node('p',refreshing?'Checking availability…':'Ranked picks are temporarily unavailable. We check again every five minutes. Your full graded history is still available.'),retry);
        return;
      }
      var stamp=new Date(baked).toLocaleString();
      host.append(node('p',(data.source==='cached'||stale?'Last available snapshot · ':'Updated ')+stamp+' · Scheduled starts shown in your local time.'));
      var filters=node('select','');filters.setAttribute('aria-label','Filter upcoming picks by sport');
      filters.add(new Option('All sports ('+rows.length+')',''));
      Array.from(new Set(rows.map(function(p){return p.league;}))).sort().forEach(function(k){filters.add(new Option(k,k));});
      // Do not substitute unrelated leagues when the last matching game starts.
      var emptySelection=selected && !rows.some(function(p){return p.league===selected;});
      if(emptySelection)filters.add(new Option(selected+' (0)',selected));
      filters.value=selected;
      filters.onchange=function(){selected=filters.value;render();};
      if(rows.length||selected)host.append(filters,document.createTextNode(' '));
      host.append(retry);
      if(emptySelection)host.append(node('p','No upcoming '+selected+' picks. Choose All sports to see other leagues.'));
      else if(!rows.length)host.append(node('p','No upcoming eligible picks in this snapshot. Check back after the next update.'));
      rows.sort(function(a,b){return Date.parse(a.start)-Date.parse(b.start);});
      rows.forEach(function(p){
        if(selected&&p.league!==selected)return;
        var item=node('article',''),a=node('a',p.name||'View graded record');
        if(/^[a-f0-9]{10}$/.test(p.id))a.href='handicappers/'+p.id+'.html';
        item.append(node('small',p.league+' · '+new Date(p.start).toLocaleString()),node('b',p.matchup),node('span',p.selection+(p.odds!=null?' · '+(p.odds>0?'+':'')+p.odds:'')),a);
        host.append(item);
      });
      expires=setTimeout(render,Math.max(1,Math.min(expiry,rows.length?Date.parse(rows[0].start):expiry)-now+5));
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
