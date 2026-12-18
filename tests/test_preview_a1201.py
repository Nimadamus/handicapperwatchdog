"""Preview a1201 regression tests: PT dates, removed-profile links, stale check dates. Run: python -m pytest tests/test_preview_a1201.py -q"""
import json, os, sys, datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import build


def test_pt_day_evening_utc_is_previous_pacific_day():
    assert build.pt_day('2026-12-01T02:13:00Z') == '2026-11-30'      # 6:13 PM PST on 30 Nov
    assert build.pt_day('2026-12-01T02:13:00+00:00') == '2026-11-30'
    assert build.pt_day('2026-07-04T06:59:00Z') == '2026-07-03'      # PDT, 11:59 PM
    assert build.pt_day('2026-07-04T07:00:00Z') == '2026-07-04'


def test_pt_day_passthrough_and_empty():
    assert build.pt_day('2026-11-30') == '2026-11-30'
    assert build.pt_day('') is None and build.pt_day(None) is None
    assert build.pt_day('2026-11-30T20:00:00') == '2026-11-30'        # naive = UTC, 12 PM PST
    assert build.pt_day('garbage-value-xx') is None  # Invalid timestamps cannot identify a pick day.
    assert build.pt_day('2026-02-30') is None


def test_unlink_missing_profiles(tmp_path):
    site = tmp_path
    (site / 'handicappers').mkdir()
    (site / 'handicappers' / 'aaaaaaaaaa.html').write_text('x', encoding='utf-8')
    (site / 'research').mkdir()
    page = site / 'research' / 'weekly.html'
    page.write_text('<p><a href="../handicappers/aaaaaaaaaa.html">Kept</a> and <a class="c" href="../handicappers/2c48d0dfdc.html">Gone <b>Guy</b></a></p>', encoding='utf-8')
    fixed = build._unlink_missing_profiles(str(site))
    out = page.read_text(encoding='utf-8')
    assert fixed == {'research/weekly.html': ['2c48d0dfdc']}
    assert 'href="../handicappers/aaaaaaaaaa.html">Kept</a>' in out
    assert '<span class="gone">Gone <b>Guy</b></span>' in out and '2c48d0dfdc' not in out
    assert build._unlink_missing_profiles(str(site)) == {}           # idempotent


def test_stale_checks(tmp_path):
    (tmp_path / 'sportsbooks.json').write_text(json.dumps({'checked_iso': '2026-10-27'}), encoding='utf-8')
    (tmp_path / 'reviews_v2').mkdir()
    (tmp_path / 'reviews_v2' / 'a.json').write_text(json.dumps({'slug': 'a', 'checked_iso': '2026-11-22'}), encoding='utf-8')
    (tmp_path / 'reviews_v2' / 'b.json').write_text(json.dumps({'slug': 'b', 'updated_iso': '2026-09-01'}), encoding='utf-8')
    got = build.stale_checks(str(tmp_path), today=dt.date(2026, 12, 1))
    assert got == [('sportsbooks edition', '2026-10-27', 35), ('review b', '2026-09-01', 91)]
