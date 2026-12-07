/* Review pages: contents marker, chart read outs. The page is complete without it. */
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
