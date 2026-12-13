"""Private staff register. Only references and workflow metadata belong here."""
import argparse
import os
from pathlib import Path
import re
import sqlite3

STATES = ('received', 'reviewing', 'awaiting-reply', 'reported', 'verified', 'unresolved', 'withdrawn')
REF = re.compile(r'[A-Za-z0-9_-]{8,64}')


def connect(path):
    path = path.resolve()
    if path.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError('Keep staff data outside the website repository.')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path, isolation_level=None)
    db.execute('''CREATE TABLE IF NOT EXISTS events (
        seq INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
        original TEXT NOT NULL, message TEXT NOT NULL, status TEXT NOT NULL,
        evidence TEXT, reply TEXT, conflict INTEGER NOT NULL)''')
    return db


def record(db, original, message, status, evidence=None, reply=None, conflict=False):
    if not all(REF.fullmatch(x) for x in (original, message, evidence, reply) if x is not None):
        raise ValueError('Use Watchdog references only.')
    if status not in STATES:
        raise ValueError('Unknown state')
    db.execute('BEGIN IMMEDIATE')
    try:
        rows = db.execute('SELECT message,status,conflict FROM events WHERE original=? ORDER BY seq',
                          (original,)).fetchall()
        if not rows and (status != 'received' or message != original):
            raise ValueError('Start with the original receipt.')
        if rows and status == 'received':
            raise ValueError('Case already exists.')
        if db.execute('SELECT 1 FROM events WHERE message=? AND original<>?', (message,original)).fetchone():
            raise ValueError('Reference belongs to a different case.')
        if rows and rows[-1][1] in ('verified','withdrawn','unresolved') and status != 'reviewing':
            raise ValueError('Reopen for review before changing a closed outcome.')
        if rows and rows[-1][1] == status and message == rows[-1][0]:
            raise ValueError('Duplicate update.')
        known = {r[0] for r in rows}
        if evidence or reply:
            if status != 'verified':
                raise ValueError('Corroboration references apply to verified outcomes only.')
        if status == 'verified':
            if not rows or rows[-1][1] != 'reported':
                raise ValueError('Record the reported outcome first.')
            if evidence not in known or reply not in known or evidence == reply:
                raise ValueError('Two distinct reviewed references in this case are required.')
        db.execute('INSERT INTO events(original,message,status,evidence,reply,conflict) VALUES(?,?,?,?,?,?)',
                   (original,message,status,evidence,reply,int(conflict or any(r[2] for r in rows))))
        db.commit()
    except Exception:
        db.rollback()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['queue','history',*STATES])
    parser.add_argument('original', nargs='?')
    parser.add_argument('--message')
    parser.add_argument('--evidence')
    parser.add_argument('--reply')
    parser.add_argument('--related-party', action='store_true')
    parser.add_argument('--corroborated', action='store_true',
                        help='Staff checked identity, dated evidence and the outcome independently.')
    args = parser.parse_args()
    if args.action != 'queue' and not args.original:
        parser.error('Supply the original reference.')
    if args.action == 'verified' and not args.corroborated:
        parser.error('Review the source documents first, then attest with --corroborated.')
    os.umask(0o077)
    db = connect(Path.home()/'.hwd'/'disputes.sqlite')
    if args.action not in ('queue','history'):
        record(db,args.original,args.message or args.original,args.action,args.evidence,args.reply,args.related_party)
    if args.action == 'queue':
        result = db.execute('SELECT * FROM events WHERE seq IN (SELECT MAX(seq) FROM events GROUP BY original) ORDER BY seq')
    else:
        result = db.execute('SELECT * FROM events WHERE original=? ORDER BY seq',(args.original,))
    print('Event | UTC | Original | Message | State | Evidence | Reply | Related party')
    for row in result:
        print(' | '.join(str(x) if x is not None else '-' for x in row))
    db.close()


if __name__ == '__main__':
    main()
