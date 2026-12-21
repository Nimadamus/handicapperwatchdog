/* Review pages: contents marker, chart read outs. The page is complete without it. */
(function () {
  var filters = document.querySelector('.report-tabs');
  if (!filters) return;
  var controls = filters.querySelectorAll('button[data-show]');
  if (controls.length < 3) return;
  var entries = document.querySelectorAll('#report-list [data-report]');
  controls.forEach(function (button) {
    button.addEventListener('click', function () {
      var group = button.dataset.show;
      controls.forEach(function (other) {
        other.setAttribute('aria-pressed', String(other === button));
      });
      entries.forEach(function (entry) {
        entry.hidden = group !== 'all' && entry.dataset.report !== group;
      });
    });
  });
  filters.hidden = false;
})();

(function () {
  var links = [].slice.call(document.querySelectorAll('.rtoc a')), nav = document.querySelector('.rtoc');
  var secs = links.map(function (a) { return document.getElementById(a.hash.slice(1)); }), cur = -1, wait = 0;
  function mark() {
    wait = 0;
    var line = innerWidth > 1000 ? 130 : 170, at = 0;
    secs.forEach(function (s, i) { if (s && s.getBoundingClientRect().top <= line) at = i; });
    if (innerHeight + scrollY >= document.documentElement.scrollHeight - 4) at = secs.length - 1;
    if (at === cur) return;
    if (links[cur]) { links[cur].classList.remove('on'); links[cur].removeAttribute('aria-current'); }
    cur = at;
    links[at].classList.add('on');
    links[at].setAttribute('aria-current', 'true');
    if (nav.scrollWidth > nav.clientWidth) nav.scrollLeft = links[at].offsetLeft - nav.offsetLeft - 60;
  }
  if (links.length) {
    addEventListener('scroll', function () { if (!wait) wait = requestAnimationFrame(mark); }, { passive: true });
    mark();
  }

  var tip = document.createElement('div');
  tip.className = 'tip'; tip.hidden = true; document.body.appendChild(tip);
  function show(x, y, big, text) {
    tip.textContent = '';
    if (big) { var b = document.createElement('b'); b.textContent = big; tip.appendChild(b); }
    tip.appendChild(document.createTextNode(text));
    tip.style.left = '0'; tip.hidden = false;
    tip.style.left = Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, x - tip.offsetWidth / 2)) + 'px';
    tip.style.top = (y - tip.offsetHeight - 14 < 70 ? y + 18 : y - tip.offsetHeight - 14) + 'px';
  }
  function hide() { tip.hidden = true; }
  addEventListener('scroll', hide, { passive: true });

  [].forEach.call(document.querySelectorAll('.plot'), function (p) {
    var d = JSON.parse(p.dataset.line), lo = +p.dataset.lo, hi = +p.dataset.hi, n = d.length - 1, at = n;
    var cx = document.createElement('span'); cx.className = 'cx'; cx.hidden = true; p.appendChild(cx);
    function go(i) {
      at = Math.max(0, Math.min(n, i));
      var r = p.getBoundingClientRect(), y = (hi - d[at][1]) / (hi - lo), v = d[at][1];
      cx.hidden = false; cx.style.left = 100 * at / n + '%'; cx.style.setProperty('--y', 100 * y + '%');
      show(r.left + r.width * at / n, r.top + r.height * y, (v > 0 ? '+' : '') + v.toFixed(2) + ' units', d[at][0]);
    }
    function off() { cx.hidden = true; hide(); }
    function move(e) { var r = p.getBoundingClientRect(); go(Math.round((e.clientX - r.left) / r.width * n)); }
    p.addEventListener('pointermove', move);
    p.addEventListener('pointerdown', move);
    p.addEventListener('pointerleave', off);
    p.addEventListener('blur', off);
    p.addEventListener('keydown', function (e) {
      var s = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (s) { e.preventDefault(); go(at + s); }
    });
  });
  [].forEach.call(document.querySelectorAll('[data-tip]'), function (el) {
    function on() { var r = el.getBoundingClientRect(); show(r.left + r.width / 2, r.top, '', el.dataset.tip); }
    el.addEventListener('pointerenter', on);
    el.addEventListener('pointerdown', on);
    el.addEventListener('pointerleave', hide);
  });
})();

// Cost evidence for readers considering a paid service. Inputs never leave this page.
(function () {
  'use strict';
  var match = location.pathname.match(/\/reviews\/([a-z0-9-]+)(?:\.html)?\/?$/);
  var kind = {
    'the-jewish-sharp':'seller','stu-feiner':'seller','kingcap-sports':'seller',
    'wagertalk':'market','dubclub':'market','rithmm':'model','dimers':'model',
    'juice-reel':'tracker','action-network-pro':'model','vsin-picks':'model'
  }[match && match[1]];
  var prices = document.getElementById('prices');
  if (!kind || !prices || document.getElementById('researchCost')) return;
  var questions = {
    seller:'Can you verify every loss, the posted odds and the time each pick was released? Public results may differ from a paid package.',
    market:'Check the specific seller and subscription tier. Results from one seller do not establish the record of the whole marketplace.',
    tracker:'Check which accounts and dates are included. A connected account does not establish that every wager was shared.',
    model:'Look for dated forecasts recorded before the event. Separate model estimates from actual results at available odds.'
  };
  var seller = kind === 'seller' || kind === 'market';
  var box = document.createElement('section');
  box.id = 'researchCost'; box.className = 'panel edcard';
  box.innerHTML = '<h2>' + (seller ? 'What would each pick cost?' : 'What would each day of research cost?') + '</h2>' +
    '<p>' + questions[kind] + '</p><p class="small muted">Example only. Enter your own numbers for one billing period.</p>' +
    '<div class="windowGrid"><label>Fee in USD<input type="number" inputmode="decimal" min="0" max="1000000" step="0.01" value="' + (seller ? 200 : 50) + '" required></label>' +
    '<label>' + (seller ? 'Picks received' : 'Days used') + '<input type="number" inputmode="numeric" min="1" max="100000" step="1" value="' + (seller ? 40 : 10) + '" required></label></div>' +
    '<output aria-live="polite"></output>' +
    '<details class="proSample" data-sample="fee"><summary>See a separate public record</summary><p>This example is unrelated to the service reviewed above. Compare recent ROI with the full record, then inspect the posted prices on the free sample.</p>' +
    '<a class="btn ghost" href="../handicappers/fb5fa6ab1f.html?from=review">Compare tracked results</a></details>' +
    '<p>Watchdog Pro opens the full histories of tracked accounts. It does not include this service’s private picks.</p>' +
    '<a class="btn pro" style="display:none" data-offer="review_fee" data-pro-entry href="../pricing.html">See Pro plans from $49.99/month</a>';
  var inputs = box.querySelectorAll('input');
  function calculate() {
    var valid = inputs[0].validity.valid && inputs[1].validity.valid;
    box.querySelector('output').textContent = valid ?
      '$' + (inputs[0].valueAsNumber / inputs[1].valueAsNumber).toFixed(2) + (seller ? ' per pick in fees' : ' per day of use') :
      'Enter a valid fee and a positive whole number.';
  }
  box.addEventListener('input', calculate);
  calculate();
  prices.after(box);
  function personalize() {
    HWD.ready.then(function (s) {
    if (!s.api) return;
    box.querySelector('[data-offer]').style.display = '';
    if (s.pro) {
      var a = box.querySelector('[data-offer]');
      a.href = '../dashboard.html'; a.textContent = 'Open your Pro dashboard';
    }
    });
  }
  if (window.HWD) personalize();
  else window.addEventListener('hwd-account-ready', personalize, { once:true });
})();
