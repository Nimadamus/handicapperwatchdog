// "Is your capper lucky or actually good?" Everything runs in the page: nothing typed here is sent anywhere.
const LuckMath = (() => {
  const RM = typeof ResearchMath !== 'undefined' ? ResearchMath : require('./research_math.js');
  // A price of minus 110 on both sides of a coin flip carries this much total probability. Dividing by it takes the standard
  // book margin out of a price, so the no skill win rate is exactly 50% at minus 110 and scales for favorites and underdogs.
  const MARGIN = 220 / 210;
  function noSkill(odds) { return 1 / RM.decimal(odds) / MARGIN; }
  function run(o) {
    const n = o.wins + o.losses, d = RM.decimal(o.odds), p = noSkill(o.odds), s = RM.stats(o.wins, o.losses, p);
    const roi = x => x * d - 1, need = r => o.fee > 0 && r > 0 ? o.fee / (o.month * r) : null;
    return {n, p, tail: s.tail, rate: s.rate, even: 1 / d, roi: roi(s.rate), low: roi(s.low), high: roi(s.high),
            bet: need(roi(s.rate)), betLow: need(roi(s.low)), betHigh: need(roi(s.high))};
  }
  // chance of each win total for a picker with no skill, exact, scaled from the most likely total outward
  function curve(n, p) {
    const m = Math.min(n, Math.floor((n + 1) * p)), q = new Array(n + 1).fill(0);
    q[m] = 1;
    for (let k = m; k > 0; k--) q[k - 1] = q[k] * k / (n - k + 1) * ((1 - p) / p);
    for (let k = m; k < n; k++) q[k + 1] = q[k] * (n - k) / (k + 1) * (p / (1 - p));
    const t = q.reduce((a, b) => a + b, 0);
    return q.map(x => x / t);
  }
  function verdict(r) {
    if (r.roi <= 0) return ['bad', 'Not a winning record', 'At these odds this record loses money, so there is no edge here to test.'];
    if (r.tail >= .2) return ['bad', 'Could easily be luck', 'A picker with no skill lands a record like this all the time.'];
    if (r.tail >= .05) return ['mid', 'Promising, not proven', 'Luck alone still produces this often enough that it proves little.'];
    if (r.tail >= .01) return ['good', 'Hard to explain by luck', 'Few no skill pickers get here. More graded picks would settle it.'];
    return ['good', 'Very hard to explain by luck', 'Almost no picker without skill gets here, if every pick was really graded.'];
  }
  return {noSkill, run, curve, verdict};
})();
if (typeof module !== 'undefined') module.exports = LuckMath;

if (typeof document !== 'undefined') (() => {
  const $ = id => document.getElementById(id), form = $('luckForm');
  if (!form) return;
  const F = ['wins', 'losses', 'odds', 'month', 'fee'], box = F.reduce((a, k) => (a[k] = $('lk-' + k), a), {});
  const slide = $('lk-slide'), err = $('luckErr'), out = $('luckOut'), svg = $('luckPlot');
  const minus = s => String(s).replace('-', '\u2212');
  const pct = (x, d = 1) => minus((100 * x).toFixed(d)) + '%', sgn = x => (x > 0 ? '+' : '') + pct(x);
  const usd = x => '$' + (x < 10 ? x.toFixed(2) : Math.ceil(x).toLocaleString('en-US'));
  const chance = t => t < .0001 ? 'Under 0.01%' : pct(t, t < .01 ? 2 : 1);
  function oneIn(t) {
    if (t >= .5) return 'More than half of pickers with no skill do this well or better.';
    const n = Math.round(1 / t);
    return n > 1e6 ? 'Fewer than 1 in a million pickers with no skill do this well.' : 'About 1 in ' + n.toLocaleString('en-US') + ' pickers with no skill do this well or better.';
  }
  function read() {
    const v = {};
    for (const k of F) {
      const s = box[k].value.trim().replace(/[\u2212\u2013]/g, '-').replace(/^[+$]/, '');
      if (!/^-?\d+(\.\d+)?$/.test(s)) throw [k, k === 'fee' ? 'Enter a monthly fee from $0 to $500.' : 'Fill in every box with a number.'];
      v[k] = +s;
    }
    for (const k of ['wins', 'losses']) if (v[k] < 0 || !Number.isInteger(v[k])) throw [k, 'Wins and losses must be whole numbers. Leave pushes out.'];
    if (v.wins + v.losses < 1 || v.wins + v.losses > 10000) throw ['wins', 'Enter between 1 and 10,000 graded picks in total.'];
    if (Math.abs(v.odds) < 100 || Math.abs(v.odds) > 5000) throw ['odds', 'Use American odds, like \u2212110 or +150.'];
    if (v.month < 1 || v.month > 1000 || !Number.isInteger(v.month)) throw ['month', 'Enter 1 to 1,000 picks a month.'];
    if (v.fee < 0 || v.fee > 500) throw ['fee', 'Enter a monthly fee from $0 to $500.'];
    return v;
  }
  let plot = null;
  function draw(r, wins) {
    const q = LuckMath.curve(r.n, r.p), sd = Math.sqrt(r.n * r.p * (1 - r.p));
    const lo = Math.max(0, Math.floor(Math.min(r.n * r.p - 4 * sd, wins - sd))), hi = Math.min(r.n, Math.ceil(Math.max(r.n * r.p + 4 * sd, wins + sd)));
    const W = 560, B = 176, T = 34, step = W / (hi - lo + 1), top = Math.max(...q), gap = step > 6 ? 2 : 0;
    const x = k => (k - lo) * step, group = [[], []];
    for (let k = lo; k <= hi; k++) {
      const h = Math.max(q[k] / top * (B - T), .6);
      group[k >= wins ? 1 : 0].push('M' + (x(k) + gap / 2).toFixed(2) + ' ' + B + 'v' + (-h).toFixed(2) + 'h' + Math.max(step - gap, .3).toFixed(2) + 'V' + B + 'z');
    }
    const mid = x(wins) + step / 2, end = mid > W * .62 ? 'end' : 'start', mean = Math.round(r.n * r.p);
    const at = Math.min(Math.max(x(mean) + step / 2, 145), W - 145), far = Math.abs(at - mid) > 150;
    svg.innerHTML = '<path class="rest" d="' + group[0].join('') + '"/><path class="tail" d="' + group[1].join('') + '"/>' +
      '<line class="mark" x1="' + mid + '" x2="' + mid + '" y1="20" y2="' + B + '"/>' +
      '<text class="now" x="' + (mid + (end === 'end' ? -7 : 7)) + '" y="24" text-anchor="' + end + '">This record: ' + wins + ' wins</text>' +
      '<line class="base" x1="0" x2="' + W + '" y1="' + B + '" y2="' + B + '"/>' +
      '<text x="' + (far ? at : W / 2) + '" y="198" text-anchor="middle">Typical with no skill: ' + mean + ' wins</text>';
    svg.setAttribute('aria-label', 'Chance of each win total for a picker with no skill over ' + r.n + ' picks. The typical total is ' + mean + ' wins and this record has ' + wins + '.');
    plot = {q, lo, hi};
    $('luckTip').textContent = 'Each bar is a win total. The bright part is this record or better.';
  }
  function show() {
    let v;
    F.forEach(k => box[k].removeAttribute('aria-invalid'));
    try { v = read(); } catch (e) {
      if (!Array.isArray(e)) throw e;
      box[e[0]].setAttribute('aria-invalid', 'true');
      err.textContent = e[1];
      out.classList.add('stale');
      return;
    }
    err.textContent = '';
    out.classList.remove('stale');
    const r = LuckMath.run(v), [tone, head, why] = LuckMath.verdict(r);
    out.dataset.tone = tone;
    $('lkHead').textContent = head;
    $('lkWhy').textContent = why;
    $('lkTail').textContent = chance(r.tail);
    $('lkOne').textContent = oneIn(r.tail);
    $('lkRoi').textContent = sgn(r.low) + ' to ' + sgn(r.high);
    $('lkRoiNote').textContent = 'The record itself works out to ' + sgn(r.roi) + ' ROI on ' + r.n.toLocaleString('en-US') + (r.n === 1 ? ' pick. ' : ' picks. ') +
      (r.low > 0 ? 'Even the low end makes money.' : r.high <= 0 ? 'Even the high end loses money.' : 'The range includes losing money.');
    const b = $('lkBet'), t = $('lkBetNote');
    if (!v.fee) { b.textContent = 'No fee'; t.textContent = 'Add a monthly price to see the bet size it takes to cover it.'; }
    else if (r.bet === null) { b.textContent = 'No bet size'; t.textContent = 'A record that loses money cannot cover a $' + v.fee + ' fee at any stake.'; }
    else {
      b.textContent = usd(r.bet) + ' a pick';
      t.textContent = 'Just to get back $' + v.fee + ' a month over ' + v.month + (v.month === 1 ? ' pick' : ' picks') + ', if the ' + sgn(r.roi) + ' ROI holds. ' +
        (r.betLow ? 'At the low end of the range it takes ' + usd(r.betLow) + '.' : 'At the low end of the range no bet size covers it.');
    }
    $('lkRate').textContent = 'Win rate ' + pct(r.rate) + '. Break even at these odds is ' + pct(r.even, 2) + '. A picker with no skill wins about ' + pct(r.p) + '.';
    draw(r, v.wins);
    if (+slide.value !== v.fee) slide.value = v.fee;
  }
  form.addEventListener('submit', e => { e.preventDefault(); show(); });
  form.addEventListener('input', e => { if (e.target === slide) box.fee.value = slide.value; show(); });
  form.addEventListener('click', e => {
    const b = e.target.closest('[data-rec]');
    if (!b) return;
    [box.wins.value, box.losses.value] = b.dataset.rec.split('-');
    show();
  });
  svg.addEventListener('pointermove', e => {
    if (!plot) return;
    const r = svg.getBoundingClientRect(), k = Math.min(plot.hi, plot.lo + Math.floor((e.clientX - r.left) / r.width * (plot.hi - plot.lo + 1)));
    if (k >= plot.lo) $('luckTip').textContent = 'Exactly ' + k + ' wins with no skill: ' + chance(plot.q[k]);
  });
  show();
})();
