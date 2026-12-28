// Buyer Reports and Request a Review forms. Text from the server is only ever written with textContent.
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  // Same rule as pro.js: the live site has its own API host, previews answer /api themselves.
  var API = /^(www\.)?handicapperwatchdog\.com$/.test(location.hostname) ? 'https://api.handicapperwatchdog.com' : '';
  var DOWN = 'We could not reach the server. Nothing was lost, please try again in a minute.';

  function send(path, body) {
    var ctrl = new AbortController(), timer = setTimeout(function () { ctrl.abort(); }, 45000);
    return fetch(API + path, { method: 'POST', credentials: 'omit', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body), signal: ctrl.signal })
      .then(function (r) { return r.json().then(function (d) { d.http = r.status; return d; }); })
      .catch(function () { return { error: DOWN }; })
      .finally(function () { clearTimeout(timer); });
  }
  function say(out, text, kind) { out.className = 'cfout ' + (kind || ''); out.textContent = text; }
  function val(id) { return $(id).value.trim(); }
  function flag(el, out, text) { el.setAttribute('aria-invalid', 'true'); say(out, text, 'err'); (el.matches('fieldset') ? el.querySelector('input') : el).focus(); return false; }
  function clearFlags(form) { form.querySelectorAll('[aria-invalid]').forEach(function (e) { e.removeAttribute('aria-invalid'); }); }
  function busy(form, on) { form.querySelectorAll('button[type=submit]').forEach(function (b) { b.disabled = on; }); }
  function emailOk(id) { var e = $(id); return !e.value.trim() || e.validity.valid; }

  // ----- submit a report -----
  var form = $('brf');
  if (form) {
    var out = $('b-out'), canvas = $('b-canvas'), pic = null, boxes = [], drag = null;
    var today = new Date(), month = $('b-month');
    month.max = today.getFullYear() + '-' + ('0' + (today.getMonth() + 1)).slice(-2);
    var pick = function () {
      var m = location.hash.match(/^#service=([a-z0-9-]+)$/);
      if (m) { $('b-service').value = m[1]; if (!$('b-service').value) $('b-service').value = ''; }
    };
    pick(); addEventListener('hashchange', pick);
    var count = function () { $('b-count').textContent = $('b-story').value.length.toLocaleString('en-US'); };
    $('b-story').addEventListener('input', count); count();

    var draw = function () {
      var c = canvas.getContext('2d');
      c.fillStyle = '#fff'; c.fillRect(0, 0, canvas.width, canvas.height);
      c.drawImage(pic, 0, 0, canvas.width, canvas.height);
      c.fillStyle = '#000';
      boxes.concat(drag ? [drag] : []).forEach(function (b) { c.fillRect(b.x, b.y, b.w, b.h); });
    };
    var drop = function () { if (pic && pic.close) pic.close(); pic = null; boxes = []; drag = null; $('b-proof').value = ''; $('b-shot').hidden = true; $('b-redacted').checked = false; canvas.width = canvas.height = 1; };
    $('b-proof').addEventListener('change', function () {
      var file = this.files[0];
      if (!file) { drop(); return; }
      if (!/^image\/(png|jpeg)$/.test(file.type) || file.size > 15e6) { drop(); say(out, 'Choose a PNG or JPG picture under 15 MB.', 'err'); return; }
      createImageBitmap(file).then(function (b) {
        var k = Math.min(1, 1800 / Math.max(b.width, b.height));
        pic = b; boxes = []; $('b-redacted').checked = false;
        canvas.width = Math.max(1, Math.round(b.width * k)); canvas.height = Math.max(1, Math.round(b.height * k));
        $('b-shot').hidden = false; draw(); say(out, '');
      }).catch(function () { drop(); say(out, 'That picture could not be opened. Try a PNG or JPG.', 'err'); });
    });
    var at = function (e) { var r = canvas.getBoundingClientRect(); return { x: (e.clientX - r.left) * canvas.width / r.width, y: (e.clientY - r.top) * canvas.height / r.height }; };
    var from = null;
    canvas.addEventListener('pointerdown', function (e) { if (!pic) return; e.preventDefault(); canvas.setPointerCapture(e.pointerId); from = at(e); });
    canvas.addEventListener('pointermove', function (e) {
      if (!from) return;
      var p = at(e); drag = { x: Math.min(from.x, p.x), y: Math.min(from.y, p.y), w: Math.abs(p.x - from.x), h: Math.abs(p.y - from.y) }; draw();
    });
    var finish = function () { if (drag && drag.w > 2 && drag.h > 2) boxes.push(drag); drag = null; from = null; if (pic) draw(); };
    canvas.addEventListener('pointerup', finish); canvas.addEventListener('pointercancel', finish);
    $('b-undo').addEventListener('click', function () { boxes.pop(); if (pic) draw(); });
    $('b-drop').addEventListener('click', drop);
    // The canvas is exported fresh, so covered pixels, location data and file names never leave the device.
    var proof = function () { for (var q = 0.88; q > 0.3; q -= 0.12) { var s = canvas.toDataURL('image/jpeg', q).split(',')[1]; if (s.length < 2.5e6) return s; } return ''; };

    form.addEventListener('submit', function (e) {
      e.preventDefault(); clearFlags(form); say(out, '');
      if (!val('b-service')) return flag($('b-service'), out, 'Choose the service.');
      if (!val('b-purchase')) return flag($('b-purchase'), out, 'Tell us about your purchase.');
      if (!/^20\d\d-(0[1-9]|1[0-2])$/.test(val('b-month')) || val('b-month') > month.max) return flag(month, out, 'Choose the month it happened. It cannot be in the future.');
      var ratings = {}, notes = {}, sets = form.querySelectorAll('.br-topic');
      for (var i = 0; i < sets.length; i++) {
        var on = sets[i].querySelector('input:checked'), note = sets[i].querySelector('[data-note]'), key = note.dataset.note;
        if (!on) return flag(sets[i], out, 'Choose an answer for ' + sets[i].querySelector('legend').textContent + '.');
        ratings[key] = on.value; if (note.value.trim()) notes[key] = note.value.trim();
      }
      if (val('b-story').length < 40) return flag($('b-story'), out, 'Tell us a little more, at least 40 characters.');
      if (!emailOk('b-contact')) return flag($('b-contact'), out, 'Enter a valid email, or leave it empty.');
      if (!val('b-connection')) return flag($('b-connection'), out, 'Tell us about any business connection, or choose No connection.');
      if (pic && !$('b-redacted').checked) return flag($('b-redacted'), out, 'Cover private details, then tick the box under the picture.');
      if (!$('b-truth').checked) return flag($('b-truth'), out, 'Confirm that this is your own experience.');
      if (!$('b-rules').checked) return flag($('b-rules'), out, 'Confirm that you read the rules and privacy notes.');
      var body = { website: $('b-web').value, service: val('b-service'), purchase: val('b-purchase'), month: val('b-month'), price: val('b-price'), plan: val('b-plan'), ratings: ratings, notes: notes,
        story: val('b-story'), name: val('b-name'), contact: val('b-contact'), connection: val('b-connection'), truth: true, rules: true };
      if (pic) { body.proof = proof(); body.proof_redacted = true; if (!body.proof) { say(out, 'That picture is too large. Try a smaller one.', 'err'); return; } }
      busy(form, true); say(out, 'Sending your report...');
      send('/api/reports', body).then(function (d) {
        busy(form, false);
        if (!d.ok) { say(out, d.error || DOWN, 'err'); return; }
        $('b-ref').textContent = d.ref || ''; $('b-key').textContent = d.key || '';
        $('s-ref').value = d.ref || ''; $('s-key').value = d.key || '';
        form.reset(); drop(); count(); form.hidden = true; $('b-done').hidden = false; $('b-done').focus(); $('report').scrollIntoView();
      });
    });
    $('b-save').addEventListener('click', function () {
      var url = URL.createObjectURL(new Blob(['Handicapper Watchdog buyer report\nReference: ' + $('b-ref').textContent + '\nPrivate key: ' + $('b-key').textContent +
        '\nCheck, answer or withdraw it at https://handicapperwatchdog.com/reviews/submit/#status\nKeep this file private.\n'], { type: 'text/plain' }));
      var a = document.createElement('a'); a.href = url; a.download = 'watchdog-report-' + $('b-ref').textContent + '.txt'; a.click(); setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
    });

    // ----- check, answer, withdraw -----
    var STATE = { pending: 'Waiting for a person to read it.', needs_info: 'We have a question for you.', approved: 'Approved.', rejected: 'Turned down.', unpublished: 'Removed from the site.', deleted: 'Deleted.' };
    var sout = $('s-out'), sure = false, who = null, wd = $('s-withdraw');
    var calm = function () { sure = false; wd.textContent = 'Withdraw and delete this report'; };
    var show = function (d) {
      $('s-box').hidden = false;
      $('s-state').textContent = d.service + ', sent ' + d.sent + '. ' + (STATE[d.state] || d.state) + (d.label ? ' Shown as: ' + d.label + '.' : '') + (d.reason ? ' ' + d.reason : '') +
        (d.proof === 'waiting' ? ' Your proof is waiting for review.' : d.proof === 'deleted' ? ' Your proof has been deleted.' : '');
      var list = $('s-thread'); list.textContent = '';
      (d.thread || []).forEach(function (m) { var li = document.createElement('li'), b = document.createElement('b'); b.textContent = (m.from === 'buyer' ? 'You' : 'Watchdog') + ', ' + m.date; li.append(b, m.text); list.append(li); });
      $('s-answer').hidden = d.state !== 'needs_info'; wd.hidden = d.state === 'deleted'; calm();
    };
    var fail = function (d) { if (d.ok) return false; say(sout, d.error || DOWN, 'err'); return true; };
    $('bsf').addEventListener('submit', function (e) {
      e.preventDefault(); $('s-box').hidden = true; who = { ref: val('s-ref').toUpperCase(), key: val('s-key') };
      if (!who.ref || !who.key) { say(sout, 'Enter your reference and private key.', 'err'); return; }
      say(sout, 'Checking...'); busy(this, true); var f = this;
      send('/api/reports/status', who).then(function (d) { busy(f, false); if (fail(d)) return; say(sout, ''); show(d); });
    });
    $('s-answer').addEventListener('submit', function (e) {
      e.preventDefault(); var f = this;
      if (val('s-text').length < 2) { say(sout, 'Write an answer first.', 'err'); return; }
      busy(f, true);
      send('/api/reports/reply', { ref: who.ref, key: who.key, text: val('s-text') }).then(function (d) { busy(f, false); if (fail(d)) return; $('s-text').value = ''; say(sout, 'Answer sent.', 'ok'); show(d); });
    });
    wd.addEventListener('click', function () {
      if (!sure) { sure = true; wd.textContent = 'Press again to delete it for good'; return; }
      wd.disabled = true;
      send('/api/reports/withdraw', who).then(function (d) { wd.disabled = false; calm(); if (fail(d)) return; $('s-box').hidden = true; $('s-key').value = ''; say(sout, 'Deleted. If it was published, it leaves the site at the next update.', 'ok'); });
    });
  }

  // ----- request a review -----
  var ask = $('rqf');
  if (ask) ask.addEventListener('submit', function (e) {
    e.preventDefault(); clearFlags(ask); var out = $('q-out'); say(out, '');
    if (val('q-name').length < 2) return flag($('q-name'), out, 'Enter the name of the service.');
    if (val('q-link') && !/^https?:\/\/[^\s/]+\.[^\s]+$/i.test(val('q-link'))) return flag($('q-link'), out, 'Enter a full web address that starts with https, or leave it empty.');
    if (val('q-why').length < 10) return flag($('q-why'), out, 'Tell us what to check, at least 10 characters.');
    if (!val('q-connection')) return flag($('q-connection'), out, 'Tell us about any business connection, or choose No connection.');
    if (!emailOk('q-contact')) return flag($('q-contact'), out, 'Enter a valid email, or leave it empty.');
    busy(ask, true); say(out, 'Sending your request...');
    send('/api/review-requests', { website: $('q-web').value, name: val('q-name'), link: val('q-link'), sells: val('q-sells'), why: val('q-why'), connection: val('q-connection'), contact: val('q-contact') }).then(function (d) {
      busy(ask, false);
      if (!d.ok) {
        say(out, d.error || DOWN, 'err');
        if (/^[a-z0-9-]+$/.test(d.existing || '')) { var a = document.createElement('a'); a.href = '../' + d.existing + '.html'; a.textContent = 'Read that review'; out.append(' ', a); }
        return;
      }
      $('q-ref').textContent = d.ref || ''; ask.reset(); ask.hidden = true; $('q-done').hidden = false; $('q-done').focus();
    });
  });
})();
