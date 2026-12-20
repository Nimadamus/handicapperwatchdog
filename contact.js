(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const form = el('cf');
  if (!form) return;
  const fields = el('case-details'), topic = el('cft'), message = el('cfm');
  const out = el('cfout'), send = form.querySelector('[type=submit]');
  const preview = el('case-review'), consent = el('case-consent');
  const label = form.querySelector('label[for=cfm]');
  const hint = message.placeholder;
  const value = id => el('case-' + id).value.trim();
  let approvedText = '', sending = false;
  const receipt = el('case-receipt');
  function showReceipt(original, current) {
    const ids = 'Original reference: ' + original + (original === current ? '' : ' · Update reference: ' + current);
    const text = ['Handicapper Watchdog', ids, 'Submitted: ' + new Date().toISOString(),
      'Receipt only. No verified outcome.', 'https://handicapperwatchdog.com/contact.html#follow-up'].join('\n');
    el('receipt-ids').textContent = ids;
    receipt.hidden = false;
    el('receipt-save').onclick = () => {
      const url = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}));
      const link = document.createElement('a');
      link.href = url;
      link.download = 'watchdog-receipt-' + current + '.txt';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    };
    el('receipt-update').onclick = () => {
      history.replaceState(null, '', '#follow-up');
      fromLink();
      el('case-ref').value = original;
      notice('');
      receipt.hidden = true;
      form.email.focus({preventScroll:true});
    };
  }
  const account = window.HWD;
  if (account) account.ready.then(s => {
    if (s?.email && !form.email.value && preview.hidden) form.email.value = s.email;
  });
  function notice(text, kind = '') {
    out.className = 'cfout ' + kind;
    out.textContent = text;
  }
  function edit() {
    approvedText = '';
    preview.hidden = true;
    preview.querySelector('pre').textContent = '';
    send.textContent = fields.disabled ? 'Send message' : 'Review report';
  }
  const caseTopics = new Map([['#complaint', 'Consumer complaint'], ['#follow-up', 'Complaint follow-up']]);
  let generalTopic = topic.value;
  let generalDraft = '', caseDraft = '';
  function syncLink() {
    const hash = [...caseTopics].find(([, name]) => name === topic.value)?.[0] || '';
    if (hash || caseTopics.has(location.hash)) {
      history.replaceState(history.state, '', location.pathname + location.search + hash);
    }
  }
  function configure() {
    const update = topic.value === 'Complaint follow-up';
    const on = update || topic.value === 'Consumer complaint';
    // Keep reports separate from one-step messages, including on browser Back.
    if (on && fields.disabled) {
      generalDraft = message.value;
      message.value = caseDraft;
    } else if (!on && !fields.disabled) {
      caseDraft = message.value;
      message.value = generalDraft;
    }
    if (!on) generalTopic = topic.value;
    fields.hidden = fields.disabled = el('case-actions').hidden = !on;
    el('case-update').hidden = !update;
    el('case-ref').required = update;
    el('case-ref').disabled = !update;
    consent.required = on;
    consent.checked = false;
    label.textContent = on ? 'What happened?' : 'Message';
    message.placeholder = on ? 'Describe events in order. Separate what you observed from what you suspect.' : hint;
    edit();
  }
  function fromLink() {
    const target = caseTopics.get(location.hash);
    if (sending || (!target && fields.disabled)) return;
    topic.value = target || generalTopic;
    configure();
    notice('');
    if (!target) return;
    form.scrollIntoView({block:'start',behavior:'instant'});
  }
  function report() {
    return [
      'Submitted account of events. Unverified.',
      'Subject: ' + value('name'), 'Issue: ' + value('kind'),
      value('date') && 'Incident date: ' + value('date'),
      value('place') && 'Location: ' + value('place'),
      topic.value === 'Complaint follow-up' && 'Prior reference: ' + value('ref') + '\nReported update: ' + value('stage'),
      'Account of events: ' + message.value.trim(),
      value('prior') && 'Prior contact: ' + value('prior'),
      'Evidence described: ' + value('proof'), 'Requested outcome: ' + value('goal')
    ].filter(Boolean).join('\n\n');
  }
  topic.addEventListener('change', () => { configure(); syncLink(); });
  form.addEventListener('input', () => { edit(); notice(''); });
  el('case-edit').onclick = () => { edit(); message.focus(); };
  window.addEventListener('hashchange', fromLink);
  document.querySelectorAll('a[href="#complaint"],a[href="#follow-up"]').forEach(a => {
    a.addEventListener('click', e => {
      if (a.hash === location.hash) { e.preventDefault(); fromLink(); }
    });
  });
  configure();
  fromLink();
  send.disabled = false;
  form.addEventListener('submit', async e => {
    e.preventDefault();
    if (sending || !form.reportValidity()) return;
    if (!fields.disabled && /[?&](login|session_id|token|confirm|newemail)=/i.test(report())) {
      return notice('Remove private sign-in or account links before continuing.', 'err');
    }
    const isCase = !fields.disabled;
    const body = isCase ? report() : message.value.trim();
    if (message.value.trim().length < 10) return notice('Please describe what happened in at least 10 characters.', 'err');
    if (body.length > 4000) return notice('Shorten your combined message by ' + (body.length - 4000) + ' characters.', 'err');
    if (isCase) {
      if (!value('name') || !value('proof') || !value('goal') || (el('case-ref').required && !value('ref'))) {
        return notice('Complete the required fields using more than spaces.', 'err');
      }
      const text = topic.value + '\nReply to: ' + form.email.value + '\n\n' + body;
      if (approvedText !== text) {
        approvedText = text;
        preview.querySelector('pre').textContent = text;
        preview.hidden = false;
        send.textContent = 'Send to Watchdog';
        preview.scrollIntoView({block:'start'});
        return;
      }
    }
    const original = topic.value === 'Complaint follow-up' ? value('ref') : '';
    const data = {email:form.email.value, topic:topic.value, message:body, website:form.website.value};
    const controls = [...form.elements].filter(x => !x.disabled && x.tagName !== 'FIELDSET');
    sending = true;
    controls.forEach(x => { x.disabled = true; });
    notice('Sending…');
    let sent = false;
    try {
      const response = await fetch((account?.api || '') + '/api/contact', {
        method:'POST', credentials:'include', headers:{'content-type':'application/json'}, body:JSON.stringify(data)
      });
      const result = await response.json();
      if (!response.ok || !result.ok || !result.ref) {
        notice(result.error || 'Delivery was not confirmed. Your draft is still here.', 'err');
        return;
      }
      sent = true;
      if (isCase) showReceipt(original || result.ref, result.ref);
      notice('Sent. Keep this reference for follow-up: ' + result.ref + '. Watchdog replies by email.', 'ok');
      if (!isCase && typeof window.gtag === 'function') window.gtag('event','contact_submit',{topic:data.topic});
    } catch {
      if (!sent) notice('Delivery was not confirmed. Check your inbox before retrying. Your draft is still here.', 'err');
    } finally {
      controls.forEach(x => { x.disabled = false; });
      sending = false;
      if (sent) {
        form.reset();
        configure();
        syncLink();
        out.scrollIntoView({block:'center'});
      }
    }
  });
})();
