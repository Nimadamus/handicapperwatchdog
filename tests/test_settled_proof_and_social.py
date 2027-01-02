"""Unit & boundary tests for HWD Phase 3 settled-proof.json and Phase 5 social_proof_drafts.py."""
import datetime
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools import board_preview, social_proof_drafts


def run():
    index = [
        {'id': 'a1b2c3d4e5', 'name': 'SharpCapperA', 'src': 'X', 'tier': 'established', 'picks': 420,
         'w': 225, 'l': 190, 'p': 5, 'units': 31.4, 'roi': 7.5, 'r7': {'w': 11, 'l': 4, 'picks': 15, 'net': 6.4}},
        {'id': 'b2c3d4e5f6', 'name': 'SharpCapperB', 'src': 'Covers', 'tier': 'established', 'picks': 310,
         'w': 152, 'l': 155, 'p': 3, 'units': -4.2, 'roi': -1.3, 'r7': {'w': 4, 'l': 7, 'picks': 11, 'net': -3.1}},
        {'id': 'c3d4e5f607', 'name': 'TinySample', 'src': 'X', 'tier': 'small', 'picks': 12,
         'w': 10, 'l': 2, 'p': 0, 'units': 7.5, 'roi': 62.5, 'r7': {'w': 4, 'l': 0, 'picks': 4, 'net': 4.0}},
    ]
    board_pro = {
        'a1b2c3d4e5': [
            {'d': '2026-12-30', 'sp': 'NBA', 'm': 'BOS @ LAL', 'pk': 'BOS -3.5', 'o': -110, 'r': 'W', 'f': '114-105'},
            {'d': '2027-01-02', 'sp': 'NFL', 'm': 'FUTURE @ GAME', 'pk': 'FUTURE -2.5', 'o': -110, 'r': 'W'},
            {'d': '2026-12-31', 'sp': 'NFL', 'm': 'LIVE @ GAME', 'pk': 'PENDING -1.5', 'o': -110, 'r': 'PENDING'},
        ],
        'b2c3d4e5f6': [
            {'d': '2026-12-30', 'sp': 'NHL', 'm': 'NYR @ FLA', 'pk': 'NYR +120', 'o': 120, 'r': 'L', 'f': '2-4'},
        ],
        'c3d4e5f607': [
            {'d': '2026-12-30', 'sp': 'NBA', 'm': 'SMALL @ SAMPLE', 'pk': 'SMALL -1', 'o': -110, 'r': 'W'},
        ],
    }

    with tempfile.TemporaryDirectory() as td:
        out = board_preview.write_settled_proof(td, index, board_pro, '2026-12-31T18:00:00Z', today_iso='2026-12-31')
        assert os.path.exists(os.path.join(td, 'data', 'settled-proof.json'))
        raw = json.load(open(os.path.join(td, 'data', 'settled-proof.json'), encoding='utf-8'))

    assert raw['settled_only'] is True
    selections = [x['selection'] for x in raw['receipts']]
    assert 'BOS -3.5' in selections and 'NYR +120' in selections
    assert 'FUTURE -2.5' not in selections, 'future date leaked'
    assert 'PENDING -1.5' not in selections, 'pending pick leaked'
    assert 'SMALL -1' not in selections, 'non-established account leaked'
    assert raw['summary_7d']['established_total'] == 2
    assert raw['summary_7d']['profitable_7d'] == 1
    assert raw['summary_7d']['graded_picks_7d'] == 26
    assert len(raw['top_risers_7d']) == 1 and raw['top_risers_7d'][0]['name'] == 'SharpCapperA'
    print('[PASS] HWD settled-proof.json boundary, anti-leak & 7-day summary verified')

    # Anti-cherry-picking: wins-only returns empty receipts
    win_only = board_preview.build_settled_proof(index, {'a1b2c3d4e5': [board_pro['a1b2c3d4e5'][0]]}, '2026-12-31T18:00:00Z', today_iso='2026-12-31')
    assert win_only['receipts'] == [], 'must not emit wins-only receipts'
    print('[PASS] HWD anti-cherry-pick guard verified')

    # Phase 5 social drafts generator
    bundle = social_proof_drafts.build_drafts(
        raw,
        {'totals': {'picks': 219, 'games': 31, 'accounts': 89}},
        now=datetime.datetime(2026, 12, 31, 18, 0, tzinfo=datetime.timezone.utc),
    )
    assert bundle['mode'] == 'draft_only'
    assert len(bundle['drafts']) == 2
    assert 'BOS -3.5' in bundle['drafts'][0]['text'] and 'NYR +120' in bundle['drafts'][0]['text']
    assert '219 pending picks' in bundle['drafts'][0]['text']
    assert 'utm_source=x&utm_medium=organic&utm_campaign=daily_proof' in bundle['drafts'][0]['text']
    assert 'SharpCapperA' in bundle['drafts'][1]['text']
    md = social_proof_drafts.render_markdown(bundle)
    assert 'NOT auto-posted' in md
    assert 'free trial' not in md.lower() and '$7' not in md.lower()
    print('[PASS] HWD daily proof X draft generator verified (draft-only, zero leaks, UTM intact)')
    print('\nALL HWD PHASE 3 & 5 UNIT TESTS PASSED!')


if __name__ == '__main__':
    run()
