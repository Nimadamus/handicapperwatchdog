// Watchdog Pro client: session state, checkout, sign in and decrypting Pro data (full pick ledgers).
// Loaded on every page before the page script. When the API is not reachable (a static only deploy),
// HWD.ready resolves with api:false and every Pro control says that accounts are unavailable for now.
(function () {
  'use strict';
  // Production API lives on its own subdomain (static site is on GitHub Pages); staging and dev serve /api on the same host.
  var API = /^(www\.)?handicapperwatchdog\.com$/.test(location.hostname) ? 'https://api.handicapperwatchdog.com' : '';
  // every link and data file is resolved from this script's own address, so nested pages never build a path under their own folder
  var ROOT = ((document.currentScript && document.currentScript.src) || new URL('/', location.href).href).replace(/[^/]*$/, '');
  var state = { api: false, pro: false, signed_in: false, billing: false };
  function accountRequest(url, init) {
    var ctrl = new AbortController(), timeout = setTimeout(function () { ctrl.abort(); }, 15000);
    return fetch(url, Object.assign({}, init, {signal: ctrl.signal})).then(function (r) {
      return r.json().then(function (d) {
        if (!d || typeof d !== 'object' || Array.isArray(d) || r.status >= 500) throw Error('Account request unavailable');
        d._status = r.status;
        return d;
      });
    }).finally(function () { clearTimeout(timeout); });
  }
  var post = function (path, body) {
    if (['/api/portal', '/api/login', '/api/login/verify', '/api/follows', '/api/digest', '/api/signup', '/api/prefs'].indexOf(path) >= 0) {
      return accountRequest(API + path, {method:'POST', credentials:'include',
        headers:{'content-type':'application/json'}, body: JSON.stringify(body || {})});
    }
    // checkout gets a time limit so a hanging API ends in a message, never a button stuck on "Opening secure checkout"
    var ctrl = path === '/api/checkout' ? new AbortController() : null, timer = ctrl && setTimeout(function () { ctrl.abort(); }, 20000);
    return fetch(API + path, { method: 'POST', credentials: 'include', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body || {}), signal: ctrl ? ctrl.signal : undefined })
      .then(function (r) { return r.json().then(function (d) { d._status = r.status; return d; }); })
      .finally(function () { clearTimeout(timer); });
  };
  // one failed session check must not close checkout for the whole visit: try twice more before giving up
  function session(left) {
    return accountRequest(API + '/api/me', { credentials: 'include', cache: 'no-store' })
      .then(function (d) { if (d._status !== 200) throw Error('Session unavailable'); return d; })
      .catch(function (e) {
        if (!left || (e && e.name === 'AbortError')) throw e;   // a hang already cost 15 s: never wait through it again
        return new Promise(function (res) { setTimeout(res, left === 2 ? 600 : 1800); }).then(function () { return session(left - 1); });
      });
  }
  var ready = session(2)
    .then(function (d) { state = Object.assign({ api: true }, d); checkedAt = Date.now(); return state; })
    .catch(function () { return state; });

  // Capture ?ref=CODE partner links via first-party server cookie (60 days); silently ignored when disabled.
  try {
    var _ref = new URLSearchParams(location.search).get('ref');
    if (_ref && /^[A-Za-z0-9_-]{3,32}$/.test(_ref.trim())) {
      fetch(API + '/api/partners/click', {
        method: 'POST', credentials: 'include',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ ref: _ref.trim(), landing: (location.pathname + location.search).slice(0, 200) })
      }).catch(function () {});
    }
  } catch (_) {}

  function b64bytes(s) { var b = atob(s), u = new Uint8Array(b.length); for (var i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u; }
  var keys = {}, generation = 0, checkTimer, privateOpen = false, checkedAt = 0;
  function clearPrivate() {
    generation++;
    privateOpen = false;
    clearTimeout(checkTimer);
    keys = {};
    state.pro = false;
    ['_c','_cons','_pending','_board','_follows'].forEach(function (k) { delete window.HWD[k]; });
  }
  function closePrivate() {
    var wasOpen = privateOpen;
    clearPrivate();
    if (wasOpen) {
      document.documentElement.hidden = true;
      location.reload();
    }
  }
  function scheduleCheck() {
    clearTimeout(checkTimer);
    if (!privateOpen) return;
    var until = state.grade_until * 1000;
    var delay = Math.max(0, checkedAt + 300000 - Date.now());
    if (until) delay = Math.min(delay, Math.max(0, until - Date.now()));
    checkTimer = setTimeout(function () {
      if (until && Date.now() >= until) return closePrivate();
      if (!document.hidden) window.HWD.refreshSession().catch(closePrivate);
    }, delay);
  }
  function onResume() {
    if (!privateOpen || document.hidden) return;
    if (state.grade_until && Date.now() >= state.grade_until * 1000) return closePrivate();
    scheduleCheck();
  }
  document.addEventListener('visibilitychange', onResume);
  window.addEventListener('pageshow', function (ev) { if (ev.persisted && privateOpen) closePrivate(); });
  window.addEventListener('storage', function (ev) {
    if (ev.key === 'hwd_signed_out' && state.signed_in) closePrivate();
  });
  function key(id) {
    if (!keys[id]) keys[id] = fetch(API + '/api/pro/key?id=' + encodeURIComponent(id), { credentials: 'include', cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('key ' + r.status); return r.json(); })
      .then(function (d) { return crypto.subtle.importKey('raw', b64bytes(d.key), 'AES-GCM', false, ['decrypt']); })
      .catch(function (e) { delete keys[id]; throw e; });   // a failed call can be tried again
    return keys[id];
  }
  // a file sealed with a daily key starts with its day: "20261209.<base64>"
  function openDaily(file, name) {
    if (!state.pro || !state.signed_in) return Promise.reject(Error('Sign in to Watchdog Pro.'));
    var token = generation;
    privateOpen = true;
    scheduleCheck();
    return fetch(ROOT + file, { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('file ' + r.status); return r.text(); }).then(function (text) {
      var part = text.trim().split('.');
      var old = part.length < 2;   // a file built before the daily key
      return key(old ? name : name + '-' + part[0]).then(function (k) {
        var raw = b64bytes(old ? part[0] : part[1]);
        return crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.slice(0, 12) }, k, raw.slice(12));
      }).then(function (plain) {
        var u = new Uint8Array(plain);
        if (u[0] !== 31 || u[1] !== 139) return JSON.parse(new TextDecoder().decode(u));
        return new Response(new Blob([u]).stream().pipeThrough(new DecompressionStream('gzip'))).json();   // large files are gzipped before sealing
      });
    }).then(function (data) {
      if (generation !== token || !state.pro) throw Error('Session changed');
      return data;
    });
  }

  // Content pages load this file only for the free email box (track.js sets HWD_LITE): their header and layout stay as built.
  var LITE = !!window.HWD_LITE;

  // keyboard users can jump past the header on every page
  if (!LITE) (function () {
    var m = document.querySelector('main'); if (!m || document.querySelector('a.skip')) return;
    if (!m.id) m.id = 'main';
    m.setAttribute('tabindex', '-1');
    var a = document.createElement('a'); a.href = location.pathname + location.search + '#' + m.id; a.className = 'skip'; a.textContent = 'Skip to content';
    document.body.insertBefore(a, document.body.firstChild);
  })();

  // wide tables scroll by keyboard, and the main nav has a name
  function tidy() {
    var sn = document.getElementById('sitenav'); if (sn) sn.setAttribute('aria-label', 'Main');
    [].forEach.call(document.querySelectorAll('.tw:not([tabindex])'), function (el) { tidy.n = (tidy.n || 0) + 1; el.setAttribute('tabindex', '0'); el.setAttribute('role', 'region'); el.setAttribute('aria-label', 'Scrollable table ' + tidy.n); });
  }
  if (!LITE) tidy();
  if (!LITE && window.MutationObserver) new MutationObserver(tidy).observe(document.body, { childList: true, subtree: true });

  // remember the profile or board a visitor was on when they headed to pricing or sign in, for one day
  function store(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) {} }
  function read(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href]'); if (!a) return;
    if (!/(^|\/)(pricing|account)\.html/.test(a.getAttribute('href') || '')) return;
    if (/\/(pricing|account)\.html$/.test(location.pathname)) return;
    store('hwd_return', JSON.stringify({ to: location.pathname + location.search, at: Date.now() }));
  });

  // Email typo check (preview a1201): the domain of a typed address is compared with common mail domains. A likely typo
  // (gmail.con, gmial.com, yaho.com, hotmal.com, icloud.co) returns the corrected address; otherwise null. Never blocks:
  // the first submit shows the suggestion, a second submit with the same text sends it as typed.
  var MAILDOM = ['gmail.com', 'yahoo.com', 'hotmail.com', 'outlook.com', 'icloud.com', 'aol.com', 'live.com', 'msn.com', 'me.com', 'comcast.net', 'protonmail.com', 'proton.me', 'att.net', 'sbcglobal.net', 'verizon.net', 'ymail.com', 'mac.com', 'googlemail.com'];
  // real domains that sit one or two edits from a listed one; typed exactly, they are never 'corrected'
  var REALDOM = ['mail.com', 'gmx.com', 'gmx.net', 'yahoo.ca', 'yahoo.co.uk', 'hotmail.ca', 'hotmail.co.uk', 'outlook.ca', 'live.ca', 'rocketmail.com', 'aim.com', 'email.com', 'zoho.com', 'yandex.com', 'cox.net', 'charter.net', 'bellsouth.net', 'frontier.com', 'shaw.ca', 'rogers.com', 'telus.net'];
  var TLDFIX = { con: 'com', cmo: 'com', ocm: 'com', vom: 'com', xom: 'com', comm: 'com', cm: 'com', om: 'com', co: 'com', nte: 'net', ner: 'net', nt: 'net' };
  function lev(a, b) {
    var m = a.length, n = b.length, d = [], i, j;
    for (i = 0; i <= m; i++) d[i] = [i];
    for (j = 1; j <= n; j++) d[0][j] = j;
    for (i = 1; i <= m; i++) for (j = 1; j <= n; j++) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
    }
    return d[m][n];
  }
  function emailTypo(addr) {
    var s = String(addr || '').trim().toLowerCase(), at = s.lastIndexOf('@');
    if (at < 1 || at === s.length - 1) return null;
    var user = s.slice(0, at), dom = s.slice(at + 1).replace(/\.+$/, '');
    if (MAILDOM.indexOf(dom) >= 0 || REALDOM.indexOf(dom) >= 0) return null;
    var parts = dom.split('.'), tld = parts[parts.length - 1];
    var fixed = parts.length > 1 && TLDFIX[tld] ? parts.slice(0, -1).concat(TLDFIX[tld]).join('.') : dom;
    if (MAILDOM.indexOf(fixed) >= 0) return user + '@' + fixed;
    var best = null, bd = 3;
    MAILDOM.forEach(function (m) { var k = lev(fixed, m); if (k < bd) { bd = k; best = m; } });
    // one edit on a short domain, or up to two on a longer one; an unrelated real domain (work.com) is left alone
    if (best && (bd === 1 || (bd === 2 && best.length >= 9))) return user + '@' + best;
    if (/^gmail\.[a-z]+$/.test(fixed) && fixed !== 'gmail.com') return user + '@gmail.com';
    return null;
  }
  function checkEmail(input, note) {
    var v = input.value.trim(), sug = emailTypo(v);
    if (!sug || input.getAttribute('data-typo-ok') === v) return true;
    input.setAttribute('data-typo-ok', v);
    if (note) {
      note.innerHTML = '';
      note.appendChild(document.createTextNode('Did you mean '));
      var fix = document.createElement('a'); fix.href = '#'; fix.style.textDecoration = 'underline'; fix.textContent = sug;
      fix.onclick = function (e) { e.preventDefault(); input.value = sug; input.setAttribute('data-typo-ok', sug); note.textContent = 'Fixed. Press the button again to send.'; input.focus(); };
      note.appendChild(fix);
      note.appendChild(document.createTextNode('? Press the button again to keep ' + v + '.'));
    }
    input.focus();
    return false;
  }

  window.HWD = {
    emailTypo: emailTypo,
    checkEmail: checkEmail,
    ready: ready,
    returnTo: function () {
      try { var r = JSON.parse(read('hwd_return') || 'null'); if (r && Date.now() - r.at < 864e5 && /^\/[^/]/.test(r.to) && r.to.indexOf('//') < 0) return r.to; } catch (e) {}
      return null;
    },
    clearReturn: function () { store('hwd_return', null); },
    stage: function (event) {
      function emit() { try { if (window.HWDT && HWDT.stage) HWDT.stage(event); } catch (_) {} }
      if (document.readyState === 'loading' && !window.HWDT) document.addEventListener('DOMContentLoaded', emit, {once:true});
      else emit();
    },
    state: function () { return state; },
    checkout: function (plan, email, attr, creatorCode) {
      var code = creatorCode;
      if (!code) {
        var inp = document.getElementById('hwdCreatorCode');
        if (inp && inp.value) code = inp.value.trim();
      }
      return post('/api/checkout', { plan: plan, email: email || undefined, attr: attr, creator_code: code || undefined }).then(function (d) { if (d.url) { HWD.stage('checkout_created'); location.href = d.url; } return d; });
    },
    portal: function () { return post('/api/portal').then(function (d) { if (d._status === 200 && d.url) location.href = d.url; else delete d.url; return d; }); },
    login: function (email) { return post('/api/login', { email: email }); },
    verify: function (token) { return post('/api/login/verify', { token: token }); },
    complete: function (sid) { return accountRequest(API + '/api/checkout/complete?session_id=' + encodeURIComponent(sid), { credentials: 'include', cache: 'no-store' }); },
    refreshSession: function () {
      return accountRequest(API + '/api/me', {credentials:'include', cache:'no-store'}).then(function (d) {
        if (d._status !== 200 || !d.signed_in || (state.email && state.email !== d.email)) {
          closePrivate();
          throw Error('Session not confirmed');
        }
        if (state.pro && !d.pro) closePrivate();
        Object.assign(state, d);
        checkedAt = Date.now();
        scheduleCheck();
        return d;
      });
    },
    api: API,
    changeEmail: function (email) { return post('/api/email', { email: email }); },
    confirmEmail: function (token) { return post('/api/email/confirm', { token: token }); },
    logout: function () { return post('/api/logout').then(function (d) {
      if (d._status !== 200 || !d.ok) throw Error('Sign out failed');
      clearPrivate();
      state.signed_in = false;
      store('hwd_signed_out', String(Date.now()));
      location.href = ROOT;
    }); },
    capper: function (id) { var c = this._c || (this._c = {}); return c[id] || (c[id] = openDaily('data/x/' + id + '.bin', id).catch(function (e) { delete c[id]; throw e; })); },
    // Pro preferences (daily summary, saved views, watchlist rules). Returns the stored object plus _status.
    savePrefs: function (p) { return post('/api/prefs', p); },
    // like follows(), but an API error is an error and not an empty list
    followsNow: function () {
      var self = this;
      return accountRequest(API + '/api/follows', { credentials: 'include', cache: 'no-store' }).then(function (d) {
        if (d._status !== 200 || !Array.isArray(d.ids)) throw Error('Follow list unavailable');
        self._follows = Promise.resolve(d.ids);
        return d.ids;
      });
    },
    follows: function () {
      if (!this._follows) this._follows = fetch(API + '/api/follows', { credentials: 'include', cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : { ids: [] }; })
        .then(function (d) { return d.ids || []; }).catch(function () { return []; });
      return this._follows;
    },
    follow: function (id, on) {
      var self = this;
      return post('/api/follows', { id: id, on: on }).then(function (d) { if (!Array.isArray(d.ids)) return d; self._follows = Promise.resolve(d.ids); try { if (window.gtag) gtag('event', on ? 'follow' : 'unfollow'); } catch (_) {} return d; });
    },
    // Free weekly email sign up (double opt in). Never pending picks, only graded results and new reviews.
    signup: function (email, follow, reviews, website) { return post('/api/signup', { email: email, follow: follow || undefined, reviews: !!reviews, website: website || '' }); },
    confirm: function (token) { return post('/api/signup/confirm', { token: token }); },
    digest: function (on, reviews) { return post('/api/digest', reviews == null ? { on: on } : { on: on, reviews: reviews }); },
    // Follow toggle for a profile header. Everyone can follow; signed out visitors get the free email sign up.
    followButton: function (id, pro) {
      var host = document.querySelector('.pid > div:last-child'); if (!host || document.getElementById('fbtn')) return;
      var self = this, b = document.createElement('button');
      if (!state.signed_in) {
        b.id = 'fbtn'; b.type = 'button'; b.className = 'btn sm ghost'; b.style.marginTop = '10px'; b.textContent = '☆ Follow (free weekly email)';
        host.appendChild(b);
        b.onclick = function () {
          if (document.getElementById('fsign')) return;
          var f = document.createElement('form'); f.id = 'fsign'; f.className = 'row'; f.style.marginTop = '10px';
          f.innerHTML = '<input type="email" required placeholder="you@example.com" autocomplete="email" aria-label="Email"><input name="website" tabindex="-1" autocomplete="off" style="position:absolute;left:-9999px" aria-hidden="true"><button class="btn sm" type="submit">Email me</button><p class="muted small" style="flex-basis:100%;margin:6px 0 0">Every Monday: this account’s graded results, plus the best and worst records of the week. Never picks before a game. Free, stop any time.</p>';
          host.appendChild(f);
          f.addEventListener('submit', function (e) {
            e.preventDefault(); if (!checkEmail(f.querySelector('input[type=email]'), f.querySelector('p'))) return; var sb = f.querySelector('button'); sb.disabled = true;
            self.signup(f.querySelector('input[type=email]').value, id, false, f.website.value).then(function (d) {
              f.querySelector('p').textContent = d.message || d.error || 'Something went wrong. Try again.'; sb.disabled = !!d.ok;
              if (d.ok && window.gtag) gtag('event', 'alerts_signup');
            }).catch(function () { sb.disabled = false; f.querySelector('p').textContent = 'Could not send. Try again.'; });
          });
          f.querySelector('input').focus();
        };
        return;
      }
      b.id = 'fbtn'; b.type = 'button'; b.className = 'btn sm ghost'; b.style.marginTop = '10px';
      var paint = function (on) { b.setAttribute('aria-pressed', on ? 'true' : 'false'); b.textContent = on ? '★ Following' : '☆ Follow'; };
      host.appendChild(b);
      var note = document.createElement('div'), on = false;
      note.className = 'small muted';
      note.setAttribute('role', 'status');
      host.appendChild(note);
      function change() {
        b.disabled = true;
        note.textContent = '';
        self.follow(id, !on).then(function (d) {
          if (!Array.isArray(d.ids)) {
            note.textContent = d.error || 'Could not confirm the change. Try again.';
            return;
          }
          on = d.ids.indexOf(id) >= 0;
          paint(on);
          if (on && !state.digest) self.digest(true).then(function (r) {
            if (!r.digest) throw Error();
            state.digest = true;
          }).catch(function () {
            if (on) note.textContent = 'Following. Check weekly email settings in your account.';
          });
        }).catch(function () {
          note.textContent = 'Could not confirm the change. Try again.';
        }).finally(function () { b.disabled = false; });
      }
      function load() {
        b.disabled = true;
        b.textContent = 'Loading...';
        note.textContent = '';
        self.followsNow().then(function (ids) {
          on = ids.indexOf(id) >= 0;
          paint(on);
          b.onclick = change;
        }).catch(function () {
          b.textContent = 'Retry';
          note.textContent = 'Could not load follow status.';
          b.onclick = load;
        }).finally(function () { b.disabled = false; });
      }
      load();
    },
    consensus: function () { var self = this; if (!this._cons) this._cons = openDaily('data/x/consensus.bin', 'consensus').then(function (c) { if (!(Date.now() - Date.parse(c.fetched_at) < 216e5)) throw new Error('Open contest picks are more than 6 hours old.'); return c; }).catch(function (e) { self._cons = null; throw e; }); return this._cons; },
    board: function () { var self = this; return this._board || (this._board = openDaily('data/x/board.bin', 'board').catch(function (e) { self._board = null; throw e; })); },
    // The betting board. The API opens it on the server, so no key and no sealed file reach the browser.
    // No copy is kept here: the page that asked holds it and drops it when the session closes.
    liveBoard: function () {
      if (!state.pro || !state.signed_in) return Promise.reject(Error('Sign in to Watchdog Pro.'));
      var token = generation;
      privateOpen = true;
      scheduleCheck();
      return accountRequest(API + '/api/pro/board', { credentials: 'include', cache: 'no-store' }).then(function (d) {
        if (generation !== token || !state.pro) throw Error('Session changed');
        if (d._status !== 200 || !Array.isArray(d.picks)) throw Object.assign(Error(d.error || 'The betting board could not be loaded.'), { status: d._status });
        return d;
      });
    },
    pending: function () { if (!this._pending) this._pending = openDaily('data/x/pending.bin', 'pending').catch(function (e) { window.HWD._pending = null; throw e; }); return this._pending; }
  };

  // every "unlock" call to action says plainly when checkout is not open
  ready.then(function (s) {
    document.querySelectorAll('[data-cta-note]').forEach(function (el) {
      if (s.pro) { el.textContent = 'You have Watchdog Pro. Open picks and your watchlist are on your dashboard, and full pick logs are open on every profile that has one.'; el.hidden = false; }
      else if (!s.api || !s.billing) { el.textContent = 'Watchdog Pro checkout is unavailable right now. Please try again shortly.'; el.hidden = false; }
    });
  });

  // header: account link and Pro badge
  ready.then(function (s) {
    if (LITE && !s.signed_in) return;   // content pages keep their built header for visitors; members get the same one everywhere
    var nav = document.querySelector('.top .wrap'), cta = nav && nav.querySelector('.btn.pro');
    if (!cta) return;
    var menu = document.getElementById('sitenav');
    if (s.pro) {
      cta.textContent = 'Dashboard'; cta.href = ROOT + 'dashboard.html';
      // the header button is hidden on phones, so the menu carries both links
      if (menu) [['dashboard.html', 'Dashboard'], ['account.html', 'Account']].forEach(function (x) { if (x[0] === 'dashboard.html' || !menu.querySelector('a[href$="' + x[0] + '"]')) { var m = document.createElement('a'); m.href = ROOT + x[0]; m.textContent = x[1]; if (x[0] === 'dashboard.html') { m.className = 'navdash'; menu.insertBefore(m, menu.firstChild); } else menu.appendChild(m); } });
    }
    else { cta.textContent = 'Watchdog Pro'; cta.href = ROOT + 'pricing.html'; }
    var sig = nav.querySelector('.signin');
    if (sig) { if (s.pro) sig.hidden = true; else if (s.signed_in) sig.textContent = 'Account'; }
    else if (s.api && !s.pro) {
      var a = document.createElement('a'); a.href = ROOT + 'account.html'; a.className = 'btn sm ghost'; a.textContent = s.signed_in ? 'Account' : 'Sign in';
      if (menu) {
        a.classList.add('wd-account-action');
        var narrow = a.cloneNode(true);
        narrow.className = 'wd-account-menu';
        menu.insertBefore(narrow, menu.firstChild);
      }
      nav.insertBefore(a, cta);
    }
  });
})();
