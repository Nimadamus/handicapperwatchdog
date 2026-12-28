// The moderator's page. Served only by the API host at /api/admin/reports: it is not part of the public site build.
// Every submitted word is placed with textContent, never as HTML.
export const ADMIN_HTML = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>Moderation queue | Handicapper Watchdog</title>
<style nonce="{{NONCE}}">
:root{--bg:#0a0f18;--s1:#101826;--s2:#162133;--line:#26344a;--ink:#e8eef6;--mut:#9fb0c4;--gold:#e7c675;--ok:#5fd39a;--bad:#ff8f85;--warn:#f4bd62;color-scheme:dark}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header{display:flex;gap:14px;align-items:center;flex-wrap:wrap;padding:14px 22px;border-bottom:1px solid var(--line);background:var(--s1)}
header h1{font-size:18px;margin:0;flex:1}header h1 span{color:var(--gold)}
main{max-width:1360px;margin:0 auto;padding:20px 22px 60px}
button,select,input,textarea{font:inherit;color:inherit}
button{min-height:40px;padding:8px 14px;border-radius:8px;border:1px solid var(--line);background:var(--s2);cursor:pointer;font-weight:600}
button:hover{border-color:var(--gold)}button:focus-visible,select:focus-visible,input:focus-visible,textarea:focus-visible{outline:2px solid var(--gold);outline-offset:2px}
button.go{background:var(--gold);color:#1b1505;border-color:var(--gold)}button.no{color:var(--bad);border-color:#5b2f33}
input,select,textarea{width:100%;background:#0c1420;border:1px solid var(--line);border-radius:8px;padding:9px 11px}textarea{min-height:84px;resize:vertical}
input[type=checkbox]{width:18px;height:18px;flex:none;margin:2px 0 0}
label{display:block;font-weight:600;font-size:13px;margin:12px 0 5px;color:var(--mut)}label.tick{display:flex;gap:9px;color:var(--ink);font-weight:500;font-size:14px}
.box{background:var(--s1);border:1px solid var(--line);border-radius:12px;padding:18px}.box h2{font-size:16px;margin:0 0 10px}.box h3{font-size:14px;margin:18px 0 6px;color:var(--gold)}
#login{max-width:420px;margin:60px auto}
.tabs{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 14px}.tabs button[aria-pressed=true]{border-color:var(--gold);color:var(--gold)}
.grid{display:grid;grid-template-columns:minmax(300px,420px) minmax(0,1fr);gap:18px;align-items:start}
.rows{list-style:none;margin:0 0 14px;padding:0;display:grid;gap:8px}.rows button{width:100%;text-align:left;font-weight:400;padding:12px 14px;display:grid;gap:5px}
.rows button[aria-current=true]{border-color:var(--gold);background:#1b283c}.rows b{font-size:15px}
.chips{display:flex;gap:6px;flex-wrap:wrap}.chip{font-size:12px;font-weight:600;padding:2px 8px;border-radius:99px;border:1px solid var(--line);color:var(--mut)}
.chip.warn{color:var(--warn);border-color:#6a5226}.chip.ok{color:var(--ok);border-color:#24593f}.chip.bad{color:var(--bad);border-color:#5b2f33}
.mut{color:var(--mut);font-size:13px}dl{display:grid;grid-template-columns:170px minmax(0,1fr);gap:6px 14px;margin:0}dt{color:var(--mut)}dd{margin:0;overflow-wrap:anywhere}
.private{border:1px dashed #6a5226;border-radius:10px;padding:12px 14px;margin-top:14px}.private b{color:var(--warn)}
.acts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-top:16px}.act{background:var(--s2);border:1px solid var(--line);border-radius:10px;padding:14px}.act button{margin-top:12px}.act label:first-of-type{margin-top:6px}
.log{margin:0;padding-left:18px;color:var(--mut);font-size:13px}#say{min-height:24px;margin:0 0 10px;font-weight:600}#say.bad{color:var(--bad)}#say.ok{color:var(--ok)}
img.proof{display:block;max-width:100%;max-height:520px;margin-top:10px;border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;font-size:13px}td,th{padding:4px 14px 4px 0;text-align:left}
@media(max-width:860px){.grid,.acts{grid-template-columns:minmax(0,1fr)}main{padding:16px 14px 50px}dl{grid-template-columns:minmax(0,1fr);gap:0}dd{margin-bottom:8px}header{padding:12px 14px}}
</style></head><body>
<header><h1><span>Watchdog</span> moderation queue</h1><button id="refresh" hidden>Refresh</button><button id="out" hidden>Sign out</button></header>
<main><p id="say" role="status"></p>
<form id="login" class="box" hidden><h2>Moderator sign in</h2><p class="mut">Private page. Every step taken here is logged.</p><label for="key">Moderator key</label><input id="key" type="password" autocomplete="current-password" required><p><button class="go">Sign in</button></p></form>
<div id="desk" hidden><div class="tabs" id="tabs" role="group" aria-label="Show"></div>
<div class="grid"><div><ul class="rows" id="rows"></ul><div class="box" id="fair"><h2>Even handed check</h2><p class="mut">Same rules for good and bad experiences. Stored reports by overall rating.</p><table id="bal"></table></div></div><section class="box" id="item" aria-live="polite"><p class="mut">Choose a report.</p></section></div></div></main>
<script nonce="{{NONCE}}">
'use strict';
const $ = id => document.getElementById(id), API = '/api/admin/reports';
const NAMES = {pending:'Pending',needs_info:'Waiting for buyer',approved:'Approved',rejected:'Rejected',requests:'Review requests'};
const LABELS = {firsthand:'First-hand report, unverified',evidence:'Purchase evidence reviewed',allegation:'Unresolved allegation'};
const TOPICS = {record:'Record Transparency',pricing:'Pricing & Billing',cancel:'Cancellation & Refund',support:'Customer Support',overall:'Overall Experience'};
const MARKS = {good:'Good',mixed:'Mixed',poor:'Poor',na:'Did not use'};
const BUY = {active:'Current paying customer',canceled:'Paid, then canceled',trial:'Used a free trial or free plan',tried:'Tried to buy or cancel and could not'};
const LINK = {none:'None declared',affiliate:'Affiliate or referral partner',staff:'Owner, employee or contractor',competitor:'Works for a competing service',free:'Received free access or payment',other:'Other commercial connection'};
const PROOF = {none:'No proof sent',waiting:'Proof waiting for review',matched:'Proof matched, picture deleted',not_matched:'Proof did not match, picture deleted',deleted:'Proof deleted unreviewed',expired:'Proof expired and was deleted'};
const WHY = {private_info:'Private information',off_topic:'Not about this service',not_firsthand:'Not first-hand',commercial:'Commercial connection',duplicate:'Duplicate',abuse:'Threats or personal attacks',unclear:'Not enough detail'};
let data = null, tab = 'pending', open = null;
function el(tag, props, ...kids) { const n = document.createElement(tag); for (const [k, v] of Object.entries(props || {})) { if (k === 'class') n.className = v; else if (k in n) n[k] = v; else n.setAttribute(k, v); } n.append(...kids.filter(x => x !== null && x !== undefined)); return n; }
const say = (t, kind = '') => { $('say').textContent = t; $('say').className = kind; };
async function call(path, body) {
  const r = await fetch(API + path, body ? {method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)} : {});
  const d = await r.json().catch(() => ({error:'No answer from the server.'}));
  if (r.status === 401 && path !== '/login') { gate(); throw new Error('Sign in again.'); }
  if (!r.ok) throw new Error(d.error || 'That did not work.');
  return d;
}
function gate() { $('login').hidden = false; $('desk').hidden = $('refresh').hidden = $('out').hidden = true; open = null; $('item').replaceChildren(); $('rows').replaceChildren(); $('key').focus(); }
async function load() { data = await call('/list'); $('login').hidden = true; $('desk').hidden = $('refresh').hidden = $('out').hidden = false; draw(); }
const chip = (t, kind) => el('span', {class:'chip ' + (kind || '')}, t);
function draw() {
  const count = k => k === 'requests' ? data.requests.length : data.rows.filter(r => r.state === k).length;
  $('tabs').replaceChildren(...Object.keys(NAMES).map(k => { const b = el('button', {type:'button',onclick:() => { tab = k; open = null; $('item').replaceChildren(el('p', {class:'mut'}, 'Choose a row.')); draw(); }}, NAMES[k] + ' (' + count(k) + ')'); b.setAttribute('aria-pressed', String(k === tab)); return b; }));
  const list = tab === 'requests' ? data.requests : data.rows.filter(r => r.state === tab);
  $('rows').replaceChildren(...(list.length ? list : [null]).map(r => {
    if (!r) return el('li', {class:'mut'}, 'Nothing here.');
    const b = tab === 'requests' ? el('button', {type:'button',onclick:() => request(r)}, el('b', {}, r.name), el('span', {class:'mut'}, r.date + ' · ' + r.id), r.asked_before ? el('span', {class:'chips'}, chip('asked ' + (r.asked_before + 1) + ' times')) : null)
      : el('button', {type:'button',onclick:() => show(r.id)}, el('b', {}, r.service_name), el('span', {class:'mut'}, r.date + ' · ' + r.id), el('span', {class:'chips'}, chip('Overall: ' + MARKS[r.overall], r.overall === 'good' ? 'ok' : r.overall === 'poor' ? 'bad' : 'warn'),
        r.proof === 'waiting' ? chip('proof to review', 'warn') : r.proof === 'matched' ? chip('proof matched', 'ok') : null, r.flags ? chip('private details found', 'bad') : null, r.connection !== 'none' ? chip(LINK[r.connection], 'warn') : null, r.repeat ? chip('same sender, same service', 'warn') : null, r.disputed ? chip('disputed', 'warn') : null, r.label ? chip(LABELS[r.label]) : null));
    b.setAttribute('aria-current', String(r.id === open)); return el('li', {}, b);
  }));
  $('bal').replaceChildren(el('tr', {}, el('th', {}, 'Overall'), el('th', {}, 'Approved'), el('th', {}, 'Rejected')), ...Object.entries(data.balance).map(([k, v]) => el('tr', {}, el('td', {}, MARKS[k]), el('td', {}, String(v.approved)), el('td', {}, String(v.rejected)))));
}
const dl = rows => el('dl', {}, ...rows.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v || 'Not given')]));
function request(r) {
  open = r.id; draw();
  $('item').replaceChildren(el('h2', {}, 'Review request: ' + r.name), dl([['Received', r.date], ['Website or profile', r.link], ['Sells', r.sells], ['What to check', r.why], ['Connection', LINK[r.connection]]]),
    el('div', {class:'private'}, el('b', {}, 'Private contact: '), r.contact || 'none left'), el('p', {class:'mut'}, 'A request never creates a page. Requests are deleted after 180 days.'),
    el('button', {type:'button',class:'no',onclick:() => act(r, 'delete', {})}, 'Delete request'));
}
async function act(r, action, more, note) {
  try { const d = await call('/act', {id:r.id,rev:r.rev,action,...more}); await load(); if (d.state) { tab = d.state; await show(r.id); } else { open = null; $('item').replaceChildren(el('p', {class:'mut'}, 'Deleted.')); draw(); } say(note || 'Saved.', 'ok'); }
  catch (e) { say(e.message, 'bad'); $('say').scrollIntoView({block:'center'}); }
}
const pick = (map, first) => el('select', {}, el('option', {value:''}, first), ...Object.entries(map).map(([k, v]) => el('option', {value:k}, v)));
const tick = text => { const c = el('input', {type:'checkbox'}); return [c, el('label', {class:'tick'}, c, el('span', {}, text))]; };
const card = (title, ...kids) => el('div', {class:'act'}, el('b', {}, title), ...kids);
const lab = (text, input) => el('label', {}, text, input);
async function show(id) {
  let r; try { r = await call('/item?id=' + encodeURIComponent(id)); } catch (e) { return say(e.message, 'bad'); }
  open = id; draw(); say('');
  const edits = {}, words = {price:['Price', r.price], plan:['Plan', r.plan], name:['Public name', r.name], story:['What happened', r.story]};
  for (const [k, v] of Object.entries(r.notes)) words['note_' + k] = [TOPICS[k] + ' note', v];
  const live = r.state === 'pending' || r.state === 'needs_info', fields = [];
  for (const [k, [title, v]] of Object.entries(words)) {
    if (!v) continue;
    const box = el('textarea', {value:v,oninput:() => { edits[k] = box.value; },readOnly:r.state === 'rejected'}); if (v.length < 80) box.style.minHeight = '44px';
    fields.push(el('label', {}, title + (r.flags[k] ? ' · found: ' + r.flags[k].join(', ') : ''), box)); if (r.flags[k]) fields[fields.length - 1].style.color = 'var(--bad)';
  }
  const out = [el('h2', {}, r.service_name + ' · ' + NAMES[r.state]), dl([['Reference', r.id], ['Received', r.date], ['Experience', r.month], ['Purchase status', BUY[r.purchase]], ['Connection', LINK[r.connection]], ['Proof', PROOF[r.proof]],
    ...Object.entries(TOPICS).map(([k, t]) => [t, MARKS[r.ratings[k]]]), ...(r.label ? [['Public label', LABELS[r.label]]] : []), ...(r.reason ? [['Reason', WHY[r.reason]]] : [])]),
    el('div', {class:'private'}, el('b', {}, 'Private, never published or shared: '), 'contact ' + (r.contact || 'not left')),
    el('h3', {}, 'The buyer\\'s words'), el('p', {class:'mut'}, 'You may only replace private details with [removed]. The server refuses any other change.'), ...fields];
  if (r.thread.length) out.push(el('h3', {}, 'Questions and answers (private)'), ...r.thread.map(m => el('p', {}, el('b', {}, (m.from === 'buyer' ? 'Buyer' : 'Moderator') + ': '), m.text)));
  if (r.reply) out.push(el('h3', {}, 'Seller\\'s reply, public'), el('p', {}, r.reply.text));
  if (r.corrections) out.push(el('h3', {}, 'Corrections, public'), ...r.corrections.map(c => el('p', {}, c.date + ': ' + c.text)));
  const acts = [];
  if (r.proof === 'waiting') { const hold = el('div'); acts.push(card('Proof of purchase', el('p', {class:'mut'}, 'Verifies a purchase only. Viewing is logged. The picture is deleted as soon as you choose.'),
    el('button', {type:'button',onclick:() => { hold.replaceChildren(el('img', {class:'proof',alt:'Proof of purchase sent by the buyer',src:API + '/proof?id=' + encodeURIComponent(id)})); }}, 'Open the picture'), hold,
    el('div', {class:'chips'}, el('button', {type:'button',onclick:() => act(r, 'proof_match', {})}, 'It matches'), el('button', {type:'button',onclick:() => act(r, 'proof_no_match', {})}, 'It does not match')))); }
  if (live) {
    const label = pick(r.proof === 'matched' ? LABELS : {firsthand:LABELS.firsthand,allegation:LABELS.allegation}, 'Choose the evidence label'), [c, cl] = tick('I read the whole report and applied the same rules I use for any other.');
    acts.push(card('Approve', lab('Public label', label), cl, el('button', {type:'button',class:'go',onclick:() => act(r, 'approve', {label:label.value,confirm:c.checked,edits}, 'Approved. The public site picks it up at the next build.')}, 'Approve')));
    const q = el('textarea'); acts.push(card('Ask the buyer', lab('Question, shown on their status page', q), el('button', {type:'button',onclick:() => act(r, 'request_info', {text:q.value})}, 'Send question')));
    const why = pick(WHY, 'Choose a reason'); acts.push(card('Reject', lab('Reason, shown to the buyer', why), el('button', {type:'button',class:'no',onclick:() => act(r, 'reject', {reason:why.value})}, 'Reject')));
  }
  if (r.state === 'approved') {
    const t = el('textarea', {value:r.reply ? r.reply.text : ''}), [c, cl] = tick('I checked that this came from the seller.'); acts.push(card('Seller\\'s right of reply', lab('Reply, shown under the report', t), cl, el('button', {type:'button',onclick:() => act(r, 'seller_reply', {text:t.value,confirm:c.checked})}, 'Publish reply')));
    const n = el('textarea'), nl = pick(LABELS, 'Keep the current label'); acts.push(card('Correct', lab('Correction note, shown with today\\'s date', n), lab('Label', nl), el('button', {type:'button',onclick:() => act(r, 'correct', {text:n.value,edits,...(nl.value ? {label:nl.value} : {})})}, 'Publish correction')));
    acts.push(card('Dispute', el('p', {class:'mut'}, r.disputed ? 'Marked as disputed on the public page.' : 'Marks the report as disputed and under review on the public page.'), el('button', {type:'button',onclick:() => act(r, r.disputed ? 'dispute_close' : 'dispute_open', {})}, r.disputed ? 'Close dispute' : 'Open dispute')));
    acts.push(card('Take down', el('p', {class:'mut'}, 'Removes it from the public feed now and returns it to pending.'), el('button', {type:'button',class:'no',onclick:() => act(r, 'unpublish', {})}, 'Unpublish')));
  }
  if (r.state === 'rejected') acts.push(card('Reopen', el('button', {type:'button',onclick:() => act(r, 'reopen', {})}, 'Move back to pending')));
  const [d, dt] = tick('Delete the report, contact, proof and public copy for good.'); acts.push(card('Delete', dt, el('button', {type:'button',class:'no',onclick:() => d.checked ? act(r, 'delete', {}) : say('Tick the box to delete.', 'bad')}, 'Delete')));
  out.push(el('div', {class:'acts'}, ...acts), el('h3', {}, 'Audit log'), el('ol', {class:'log'}, ...r.log.map(x => el('li', {}, new Date(x.at * 1000).toLocaleString('en-US', {timeZone:'America/Los_Angeles',dateStyle:'medium',timeStyle:'short'}) + ' PT · ' + x.who + ' · ' + x.action.replace(/_/g, ' ') + (x.detail ? ' · ' + x.detail : '')))));
  $('item').replaceChildren(...out);
}
$('login').onsubmit = async e => { e.preventDefault(); try { await call('/login', {key:$('key').value}); $('key').value = ''; say(''); await load(); } catch (x) { say(x.message, 'bad'); } };
$('refresh').onclick = () => load().then(() => say('Up to date.', 'ok'), e => say(e.message, 'bad'));
$('out').onclick = async () => { await call('/logout', {}); gate(); say('Signed out.'); };
load().catch(e => { if ($('login').hidden) say(e.message, 'bad'); else say(''); });
</script></body></html>`;
