// Shared by the homepage and interior headers. No search queries leave the browser.
(function () {
  'use strict';
  const root = new URL('.', document.currentScript.src);
  const home = document.querySelector('#vsearch');
  const header = document.querySelector('.top form.navsearch');
  if (!home && !header) return;
  // edit distance against the best matching stretch of a name, so small misspellings still find a review
  function near(a, b) {
    var best = 99;
    for (var st = 0; st <= Math.max(0, b.length - a.length); st++) {
      var w = b.substr(st, a.length + 1), prev = [], i, j;
      for (j = 0; j <= w.length; j++) prev[j] = j;
      for (i = 1; i <= a.length; i++) {
        var cur = [i];
        for (j = 1; j <= w.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === w[j - 1] ? 0 : 1));
        prev = cur;
      }
      best = Math.min(best, Math.min.apply(null, prev.slice(Math.max(0, a.length - 1))));
    }
    return best;
  }

  const catalog = [
    ['Handicapper rankings', 'cappers.html', 'Records', 'leaderboard filters'],
    ['Compare handicapper records', 'compare.html', 'Tool', 'compare records cappers'],
    ['Compare sportsbooks', 'sportsbooks/comparison/', 'Tool', 'sportsbook comparison withdrawal policies'],
    ['Subscription calculator', '#calculator', 'Tool', 'cost fees picks profit'],
    ['Is your capper lucky or good?', 'luck-calculator.html', 'Tool', 'luck calculator probability binomial coin flip skill'],
    ['Expected value calculator', 'research/tools.html#value', 'Tool', 'EV probability research tools'],
    ['Watchdog Pro', 'pricing.html', 'Membership', 'price pricing subscription'],
    ['Bankroll risk', 'research/tools.html#exposure', 'Tool', 'exposure stakes loss'],
    ['Statistical significance', 'research/tools.html#evidence', 'Tool', 'binomial confidence interval p value'],
    ['Losing streaks and drawdown', 'research/tools.html#drawdown', 'Tool', 'balance losses'],
    ['Subscription profit after fees', 'research/tools.html#fees', 'Tool', 'net units'],
    ['Sportsbook odds comparison', 'research/tools.html#prices', 'Tool', 'prices implied payout'],
    ['Historical record comparison', 'research/tools.html#history', 'Tool', 'performance public records'],
    ['Compare betting communities', 'reviews/#communities', 'Tool', 'forum forums community reviews moderation complaints'],
    ['Covers Forum', 'reviews/#covers-forum', 'Community', 'covers forum'],
    ['Reddit · r/sportsbook', 'reviews/#reddit-sportsbook', 'Community', 'reddit sportsbook potd'],
    ['Sportsbook Review Forum', 'reviews/#sbr-forum', 'Community', 'sbr forum'],
    ['TrustMyRecord', 'reviews/#trustmyrecord', 'Community', 'trust my record tmr'],
    ['Compare pick services', 'reviews/compare-paid-pick-services.html', 'Tool', 'compare paid picks pricing'],
    ['How we grade picks', 'how-we-grade.html', 'Method', 'verify results'],
    ['Scam warning signs', 'learn/scam-handicapper-red-flags.html', 'Guide', 'red flags fraud'],
    ['Handicapper directory', 'handicappers/', 'Records'],
    ['Pick service reviews', 'reviews/', 'Directory', 'handicapper reviews'],
    ['Sportsbook reviews', 'sportsbooks/', 'Directory', 'sportsbooks betting sites'],
    ['Verified records board', 'the-board.html', 'Records'],
    ['How we review pick services', 'reviews/how-we-rate.html', 'Method', 'rating methodology'],
    ['How we score sportsbooks', 'sportsbooks/how-we-score/', 'Method', 'ratings criteria'],
    ['Editorial standards', 'about.html#standards', 'Policy', 'independence ownership disclosures'],
    ['Request a correction', 'about.html#corrections', 'Policy', 'corrections dispute reply'],
    ['Industry news and consumer alerts', 'news/', 'News', 'regulatory fraud sportsbook enforcement scams protection'],
    ['Consumer complaints', 'contact.html#complaint', 'Support', 'report dispute sportsbook withdrawal refund scam forum'],
    ['Update a complaint', 'contact.html#follow-up', 'Support', 'dispute resolution reference response reply'],
    ['Contact Watchdog', 'contact.html', 'Support'],
    ['Betting guides', 'learn/', 'Directory', 'learn education'],
    ['Sportsbook restrictions', 'learn/sportsbook-restrictions.html', 'Guide', 'limits account frozen withdrawal verification void'],
    ['Variance and risk', 'learn/variance-and-risk.html', 'Guide', 'drawdown losing streak bankroll losses'],
    ['Consumer rights and disputes', 'learn/consumer-disputes.html', 'Guide', 'complaint regulator refund settlement Michigan'],
    ['Break-even win rate', 'learn/break-even-win-rate.html', 'Guide', 'breakeven'],
    ['Closing line value', 'learn/closing-line-value.html', 'Guide', 'clv'],
    ['Sample size', 'learn/sample-size.html', 'Guide'],
    ['Understanding units and ROI', 'learn/units-and-roi.html', 'Guide', 'return on investment'],
    ['Should you pay for sports picks?', 'learn/should-you-pay-for-sports-picks.html', 'Guide'],
    ['Are sports handicappers legit?', 'learn/are-sports-handicappers-legit.html', 'Guide'],
    ['Verified handicapper records', 'learn/verified-handicapper-records.html', 'Guide'],
    ['What bettors say about handicappers', 'learn/what-bettors-say-about-handicappers.html', 'Guide', 'customer reports'],
    ['Research reports', 'research/', 'Directory'],
    ['Results by sport', 'research/sports.html', 'Research'],
    ['ROI and sample size', 'research/roi-and-sample-size.html', 'Research'],
    ['Do hot handicappers stay hot?', 'research/do-hot-handicappers-stay-hot.html', 'Research', 'streaks'],
    ['Favorites vs. underdogs', 'research/favorites-vs-underdogs.html', 'Research'],
    ['Odds and profit', 'research/odds-and-profit.html', 'Research', 'prices'],
    ['State of handicapper records', 'research/state-of-records.html', 'Research'],
    ['Profitability by sample size', 'research/sample-size.html', 'Research'],
    ['Did October’s best records carry into November?', 'research/hot-hand.html', 'Research', 'hot hand'],
    ['Today’s results', 'research/today.html', 'Research', 'daily'],
    ['My account', 'account.html', 'Membership', 'login sign in billing'],
    ['My dashboard', 'dashboard.html', 'Membership', 'watchlist following'],
    ['Latest graded picks', 'picks.html', 'Records', 'settled results']
  ];
  const clean = s => String(s || '').toLowerCase().trim().replace(/^@|^u\//, '')
    .replace(/['’]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
  function entry(name, path, type, alias, detail) {
    const title = clean(name);
    return {name, path, type, detail, title, terms: title + ' ' + clean(alias)};
  }
  const shortcuts = catalog.map(args => entry(...args));
  // Exact navigation requests take precedence over partial name matches.
  const intents = new Map();
  function destination(path, phrases) {
    phrases.forEach(phrase => intents.set(phrase, path));
  }
  destination('account.html', ['account','my account','sign in','signin','log in','login','billing','manage subscription']);
  destination('dashboard.html', ['dashboard','my dashboard','watchlist','my watchlist','following']);
  destination('pricing.html', ['watchdog pro','pro','membership','pricing','price','subscribe','subscription','upgrade','plans']);
  destination('picks.html', ['graded picks','latest picks','latest graded picks','settled picks']);
  destination('cappers.html', ['rankings','leaderboard','handicapper rankings']);
  const pendingTerms = ['pending','pending picks','open picks','upcoming picks','handicapper picks'];
  let memberAccess = false;
  function personalize(session) {
    if (session.signed_in || session.pro) {
      const accountLink = document.querySelector('#sitenav .mobonly[href="account.html"]');
      if (accountLink) accountLink.textContent = 'Account';
    }
    if (session.pro) {
      memberAccess = true;
      document.querySelectorAll('[data-pro-entry]').forEach(a => {
        // The homepage product panel owns its illustration, icon and CTA labels.
        if (a.closest('.arena')) return;
        a.href = new URL('dashboard.html', root);
        a.textContent = 'Open my dashboard →';
      });
      document.querySelectorAll('.p3price, #pro .price').forEach(el => { el.hidden = true; });
      const member = shortcuts.findIndex(x => x.path === 'dashboard.html');
      shortcuts[member] = entry('Watchdog Pro dashboard', 'dashboard.html', 'Membership', 'watchlist dashboard');
      destination('dashboard.html', ['watchdog pro','pro','upgrade','subscribe']);
      if (!dismissed && document.activeElement === input) show();
    }
  }
  function connectAccount() {
    if (window.HWD) HWD.ready.then(personalize);
  }
  if (window.HWD) connectAccount();
  else window.addEventListener('hwd-account-ready', connectAccount, {once:true});
  // Buyer reports use slug/name pairs. Older builds publish a flat review index.
  function reviewRows(data) {
    if (Array.isArray(data)) return data;
    return data.services.map(([slug, name]) => ({
      name, page: 'reviews/' + encodeURIComponent(slug) + '.html'
    })).concat(data.sportsbooks || []);
  }
  const feeds = [
    {file: 'services', label: 'Reviews', parse: rows => reviewRows(rows).map(r =>
      entry(r.name, r.page, r.name === 'ESPN BET' ? 'Status note' : r.kind || 'Review · Pick service',
        r.name === 'ESPN BET' ? 'theScore Bet' : r.kind ? 'sportsbook review' : 'pick service review'))},
    {file: 'ids', label: 'Records', parse: data => ({
      sports: data.sports.map(s => entry(s, 'cappers.html?sport=' + encodeURIComponent(s), 'Sport rankings')),
      profiles: data.ids.map(([id, picks, record, name, u]) => ({
        ...entry(name || '#' + id.slice(0, 6), 'handicappers/' + (u ? u + '/' : encodeURIComponent(id) + '.html'),
          'Record', '', picks ? record + ' · ' + picks.toLocaleString('en-US') + ' graded picks' : 'No graded picks yet'),
        id, picks
      }))
    })}
  ];
  function load(feed) {
    if (feed.data || feed.pending) return feed.pending;
    feed.failed = false;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 8000);
    feed.pending = fetch(new URL('data/' + feed.file + '.json', root), {signal: ctrl.signal})
      .then(r => {
        if (!r.ok) throw Error('Search data unavailable');
        return r.json();
      }).then(data => { feed.data = feed.parse(data); })
      .catch(() => { feed.failed = true; })
      .finally(() => {
        clearTimeout(timer);
        feed.pending = null;
        if (document.activeElement === input && !dismissed && input.value.trim()) show();
      });
    return feed.pending;
  }

  function find(raw) {
    const q = clean(raw), terms = q.split(' ');
    if (!q) return [];
    const services = feeds[0].data || [], data = feeds[1].data || {};
    const hits = [];
    if (!/^(@|u\/|#)/i.test(raw.trim())) {
      const path = intents.get(q);
      if (pendingTerms.includes(q)) {
        const target = memberAccess ? 'betting-board.html' : 'pending-picks.html';
        add(entry('Pending picks', target, 'Watchdog Pro', '', memberAccess ? 'Open tracked picks' : 'See what is waiting on a result'), -1);
      } else if (path) {
        const target = shortcuts.find(item => item.path === path);
        if (target) add(target, -1);
      }
    }
    function add(row, rank) { hits.push({row, rank}); }
    for (const item of [...services, ...shortcuts, ...(data.sports || [])]) {
      if (item.title === q) add(item, 0);
      else if (item.title.startsWith(q)) add(item, 2);
      else if (item.title.replace(/ /g, '').includes(q.replace(/ /g, ''))) add(item, 4);
      else if (terms.every(t => item.terms.includes(t))) add(item, 5);
    }
    const byId = /^[0-9a-f]{2,10}$/.test(q);
    for (const item of data.profiles || []) {
      if (item.id === q || item.title === q) add(item, 1);
      else if (q.length >= 2 && item.title.startsWith(q)) add(item, 3);
      else if (q.length >= 2 && item.title.includes(q)) add(item, 6);
      else if (byId && item.id.startsWith(q)) add(item, raw.trim().startsWith('#') ? 1 : 7);
    }
    hits.sort((a, b) => a.rank - b.rank || (b.row.picks || 0) - (a.row.picks || 0));
    if (!hits.length && q.length >= 4 && q.length <= 40) {
      return services.map(row => ({row, distance: near(q, row.title)}))
        .filter(x => x.distance <= (q.length < 6 ? 1 : 2)).sort((a, b) => a.distance - b.distance)
        .slice(0, 3).map(x => ({...x.row, detail: 'Similar name'}));
    }
    const seen = new Set();
    return hits.filter(({row}) => {
      if (seen.has(row.path)) return false;
      seen.add(row.path);
      return true;
    }).slice(0, 8).map(x => x.row);
  }

  const form = home || header, input = form.querySelector('input[name=q]');
  if (!input) return;
  const menu = document.querySelector('#navtoggle');
  let panel, trigger;
  if (!home) {
    trigger = document.createElement('button');
    trigger.className = 'wd-open';
    trigger.type = 'button';
    trigger.setAttribute('aria-label', 'Search Watchdog');
    trigger.setAttribute('aria-haspopup', 'dialog');
    trigger.innerHTML = '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="m13 13 5 5"/></svg><span>Search</span>';
    header.replaceWith(trigger);
    header.className = 'wd-form';
    panel = document.createElement('dialog');
    panel.className = 'wd-dialog';
    panel.setAttribute('aria-labelledby', 'wd-title');
    panel.innerHTML = '<div class="wd-head"><h2 id="wd-title">Search Watchdog</h2><button type="button" aria-label="Close search">×</button></div>';
    panel.append(header);
    document.body.append(panel);
    panel.querySelector('button').onclick = () => panel.close();
    panel.addEventListener('click', e => { if (e.target === panel) {
      const r = panel.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) panel.close();
    }});
    panel.addEventListener('close', () => {
      hide();
      if (panel.returnValue !== 'destination') trigger.focus();
      panel.returnValue = '';
    });
    input.type = 'search';
    input.placeholder = 'Search records, reviews, tools and guides';
    header.querySelector('svg')?.remove();
  }
  const box = form.querySelector('#vlist') || form.appendChild(document.createElement('ul'));
  box.id = 'vlist';
  box.classList.add('wd-results');
  box.setAttribute('role', 'listbox');
  box.setAttribute('aria-label', 'Search suggestions');
  box.hidden = true;
  form.autocomplete = 'off';
  for (const [attr, value] of Object.entries({role: 'combobox', 'aria-controls': box.id,
    'aria-autocomplete':'list', 'aria-expanded':'false', 'aria-label':'Search records, reviews, tools and guides'})) input.setAttribute(attr, value);
  const status = document.createElement('div');
  status.className = 'wd-message';
  status.setAttribute('role','status');
  form.append(status);
  let selected = -1, dismissed = true, matches = [];
  // A closed or edited search must never resume navigation after a slow feed loads.
  let revision = 0;
  function hide() {
    revision++;
    dismissed = true;
    box.hidden = true;
    status.textContent = '';
    input.setAttribute('aria-expanded','false');
    input.removeAttribute('aria-activedescendant');
    selected = -1;
  }
  function show() {
    const q = input.value.trim();
    const prev = matches[selected]?.path;
    matches = q ? find(q) : shortcuts.slice(0, 6);
    selected = prev ? matches.findIndex(x => x.path === prev) : -1;
    const errors = feeds.filter(f => f.failed).map(f => f.label);
    const busy = feeds.some(f => f.pending);
    const message = !q ? 'Quick links' : busy ? 'Searching…' :
      errors.length ? errors.join(' and ') + ' unavailable. Refocus to retry.' :
      matches.length ? matches.length + (matches.length === 1 ? ' match' : ' matches') : 'No matches. Try a name, sport or tool.';
    status.textContent = message;
    const note = document.createElement('li');
    note.setAttribute('role','presentation');
    note.className = 'wd-note';
    note.textContent = message;
    box.replaceChildren(note);
    matches.forEach((row, i) => {
      const li = document.createElement('li'), a = document.createElement('a');
      li.setAttribute('role','option');
      li.id = 'wd-option-' + i;
      a.href = new URL(row.path, root).href;
      if (row.path === 'pricing.html') a.dataset.offer = 'search';
      a.tabIndex = -1;
      const name = document.createElement('strong'), type = document.createElement('span');
      name.textContent = row.name;
      type.textContent = row.type;
      a.append(name, type);
      if (row.detail) {
        const sub = document.createElement('small');
        sub.textContent = row.detail;
        a.append(sub);
      }
      li.append(a);
      box.append(li);
    });
    box.hidden = false;
    input.setAttribute('aria-expanded','true');
    select(selected);
  }
  function select(i) {
    selected = i;
    box.querySelectorAll('[role=option]').forEach((el, j) => el.setAttribute('aria-selected', String(j === i)));
    if (i < 0) input.removeAttribute('aria-activedescendant');
    else {
      const option = box.children[i + 1];
      input.setAttribute('aria-activedescendant',option.id);
      option.scrollIntoView({block:'nearest'});
    }
  }
  function open() {
    if (menu) menu.checked = false;
    if (panel && !panel.open) panel.showModal();
    input.focus();
    if (home) input.scrollIntoView({block:'center',behavior:'instant'});
  }
  (trigger || document.querySelector('#closeVerify'))?.addEventListener('click', e => { e.preventDefault(); open(); });
  if (menu) {
    menu.setAttribute('aria-controls', 'sitenav');
    menu.setAttribute('aria-label', 'Main menu');
    document.addEventListener('pointerdown', e => {
      if (menu.checked && !e.target.closest('.top')) menu.checked = false;
    });
    const nav = document.querySelector('#sitenav');
    document.addEventListener('focusin', e => {
      if (menu.checked && e.target !== menu && !nav?.contains(e.target)) menu.checked = false;
    });
    window.matchMedia('(min-width: 1101px)').addEventListener('change', () => { menu.checked = false; });
    nav?.addEventListener('click', e => {
      if (e.target.closest('a')) menu.checked = false;
    });
  }
  document.addEventListener('keydown', e => {
    if (e.key === '/' && !e.ctrlKey && !e.altKey && !e.metaKey && !e.target.closest('input, textarea, select, [contenteditable]')) {
      e.preventDefault(); open();
    }
    if (e.key === 'Escape' && menu?.checked) {
      menu.checked = false;
      menu.focus();
    }
  });
  input.addEventListener('focus', () => { dismissed = false; feeds.forEach(load); show(); });
  input.addEventListener('click', () => { if (dismissed) { dismissed = false; show(); } });
  input.addEventListener('input', () => { revision++; dismissed = false; selected = -1; show(); });
  input.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      e.preventDefault();
      hide();
      if (panel?.open) panel.close();
      return;
    }
    if (!['ArrowDown','ArrowUp'].includes(e.key)) return;
    e.preventDefault();
    if (dismissed) { dismissed = false; show(); }
    revision++;
    if (matches.length) select(e.key === 'ArrowDown' ? (selected + 1) % matches.length : selected < 1 ? matches.length - 1 : selected - 1);
  });
  if (home) {
    document.addEventListener('pointerdown', e => { if (!form.contains(e.target)) hide(); });
    form.addEventListener('focusout', e => { if (e.relatedTarget && !form.contains(e.relatedTarget)) hide(); });
  }
  function follow(path) {
    const destination = new URL(path, root);
    hide();
    if (panel?.open && destination.hash &&
        destination.origin === location.origin && destination.pathname === location.pathname) {
      panel.close('destination');
    }
    location.assign(destination);
  }
  box.addEventListener('click', event => {
    const anchor = event.target.closest('a');
    if (anchor && anchor.hash && anchor.pathname === location.pathname &&
        !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      follow(anchor.href);
    }
  });
  function activate(row) {
    // Submit the same link as a pointer selection, including same-page handling.
    const url = new URL(row.path, root).href;
    const anchor = Array.from(box.querySelectorAll('a')).find(a => a.href === url);
    if (anchor) anchor.click();
    else follow(row.path);
  }
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const request = ++revision;
    const q = input.value;
    if (!q.trim() && selected < 0) { input.focus(); return; }
    if (dismissed) { input.focus(); dismissed = false; show(); }
    const chosen = matches[selected];
    if (chosen) { activate(chosen); return; }
    await Promise.all(feeds.map(f => f.pending));
    if (revision !== request || dismissed || input.value !== q || (panel && !panel.open)) return;
    const match = find(q)[0];
    if (match) activate(match);
    else { input.focus(); show(); }
  });
})();

// keyboard users can jump past the header on every page
(function () {
  function add() {
    var m = document.querySelector('main'); if (!m || document.querySelector('a.skip')) return;
    if (!m.id) m.id = 'main';
    m.setAttribute('tabindex', '-1');
    var a = document.createElement('a'); a.href = location.pathname + location.search + '#' + m.id; a.className = 'skip'; a.textContent = 'Skip to content';
    // Hash routes hold active calculators, dashboard tabs and shared filters.
    a.addEventListener('click', function (e) {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      m.focus({preventScroll: true});
      m.scrollIntoView({block: 'start'});
    });
    document.body.insertBefore(a, document.body.firstChild);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})();
