"""DRY RUN ONLY. Renders the 1 hour and 24 hour checkout reminder drafts to files. There is no send code in this file and nothing imports it.

Rules the live job must follow if the owner approves it (none of this is switched on):
  1. Consent: only a buyer who ticks an unticked box under the email field, "Email me a link if I do not finish". No tick, no email.
  2. One email at 1 hour and one at 24 hours per checkout, never more than one pair per address in 30 days.
  3. Skip when any checkout for that address was paid, when the address is on the unsubscribe or bounce list, or when it is a QA address.
  4. Both reminders carry a one click unsubscribe link, the List-Unsubscribe header and the postal address.
  5. Sent through Brevo from contact@handicapperwatchdog.com. No discount, no countdown, no claim about results.
"""
import html
import os
import sys

FROM = 'contact@handicapperwatchdog.com'
PRICE = 'Watchdog Pro is $49.99 a month, cancel anytime, or $499 once for lifetime access.'
WHAT = ('It opens the complete graded log behind each tracked account, the filters and comparisons, and eligible pending picks from tracked public accounts. '
        'It does not include any seller\u2019s paid picks.')
MAILS = {
    '1h': ('Your Watchdog Pro checkout is not finished', [
        'You started a Watchdog Pro checkout and it was not completed. You have not been charged for it.',
        PRICE, WHAT, 'If something went wrong on the payment page, reply to this email and tell us what you saw.'], 'Return to checkout'),
    '24h': ('Last note about your Watchdog Pro checkout', [
        'This is the last email about the checkout you started yesterday. You have not been charged for it.',
        'The record, units, ROI and 10 latest graded picks stay free on every profile, so you can keep checking accounts without paying.',
        PRICE], 'See Watchdog Pro'),
}


def render(kind, link, unsub, postal):
    subject, paras, button = MAILS[kind]
    foot = 'You asked for this reminder at checkout. Stop these reminders: '
    text = '\n\n'.join(paras + [button + ': ' + link, 'Handicapper Watchdog', postal, foot + unsub, '21+. Gambling problem? Call 1 800 GAMBLER.'])
    e = html.escape
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title></head>'
            '<body style="margin:0;background:#eef2f6;font-family:Arial,sans-serif;color:#142536"><div style="max-width:560px;margin:0 auto;padding:28px 20px">'
            '<div style="background:#fff;border-radius:12px;padding:28px"><h1 style="font-size:22px;line-height:1.3;margin:0 0 16px">%s</h1>%s'
            '<p style="margin:22px 0"><a href="%s" style="display:inline-block;background:#0b3a5e;color:#fff;text-decoration:none;font-weight:bold;padding:13px 20px;border-radius:8px">%s</a></p>'
            '<p style="font-size:16px;margin:0">Handicapper Watchdog</p></div><p style="font-size:12px;line-height:1.6;color:#53677a">%s<br>%s<a href="%s" style="color:#53677a">Unsubscribe</a><br>'
            '21+. Gambling problem? Call 1 800 GAMBLER.</p></div></body></html>') % (
        e(subject), e(subject), ''.join('<p style="font-size:16px;line-height:1.6;margin:0 0 14px">%s</p>' % e(p) for p in paras), e(link), e(button), e(postal), e(foot), e(unsub))
    return subject, text, page


def main(out):
    os.makedirs(out, exist_ok=True)
    for kind in MAILS:
        subject, text, page = render(kind, 'https://handicapperwatchdog.com/pricing.html?src=reminder_' + kind, 'https://api.handicapperwatchdog.com/UNSUBSCRIBE_LINK', '[postal address from MAIL_POSTAL]')
        with open(os.path.join(out, 'reminder_%s.txt' % kind), 'w', encoding='utf-8') as f:
            f.write('From: Handicapper Watchdog <%s>\nTo: buyer@example.com\nSubject: %s\nDRY RUN, NOT SENT\n\n%s\n' % (FROM, subject, text))
        with open(os.path.join(out, 'reminder_%s.html' % kind), 'w', encoding='utf-8') as f:
            f.write(page)
        print('wrote', kind, '(dry run, nothing sent)')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'emails/dry_run')
