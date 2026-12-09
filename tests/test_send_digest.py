import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import send_digest as d


def cap(i, net, picks=200, week=10):
    return {'id': i, 'name': 'n' + i, 'src': 'X', 'w': 100, 'l': 90, 'picks': picks, 'units': 5.0,
            'r7': {'picks': week, 'w': 6, 'l': 4, 'net': net}}


C = [cap('a', 9), cap('b', 4), cap('c', 2), cap('d', 1), cap('e', -3), cap('f', -8), cap('g', 50, picks=99), cap('h', 40, week=4)]

b = d.board(C)
assert b.index('na (X)') < b.index('nb (X)') < b.index('Worst week') < b.index('nf (X)') < b.index('ne (X)')
assert 'nd (X)' not in b and 'ng (X)' not in b and 'nh (X)' not in b   # fourth best, too few all time, too few this week
assert d.board([cap('g', 50, picks=99)]) is None

acct = {'follows': [], 'reviews': False, 'unsub': 'https://x/u'}
by = {c['id']: c for c in C}
assert 'This week on the board' in d.body_for(acct, by, [], b)   # a subscriber who follows nobody still gets something
assert d.body_for(acct, by, [], None) is None
t = d.body_for({**acct, 'follows': ['a']}, by, [], b)
assert t.index('Accounts you follow') < t.index('This week on the board') and t.endswith('https://x/u')
print('send_digest ok')
