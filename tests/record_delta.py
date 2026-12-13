import unittest,sys
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import build

class Records(unittest.TestCase):
    def test_windows(self):
        for end in (date(2026,12,12),date(2026,3,9),date(2026,11,2),date(2028,3,1)):
            rows=[dict(game=(end-timedelta(days=k)).isoformat()) for k in range(-1,370)]+[{},dict(game='2026-13-50'),dict(game='2026-12-08broken')]
            with patch.object(build,'BUILD_DAY',end):
                for n in [7,30,90,365]:
                    a=build.window_rows(rows,n)
                    self.assertEqual(len(a),n)
                    self.assertEqual(a[-1]['game'],(end-timedelta(days=n-1)).isoformat())
    def test_midnight(self):
        with patch.object(build,'BUILD_DAY',date(2026,12,12)):
            a=[dict(game=t) for t in ['2026-12-06T07:59:59Z','2026-12-06T08:00:00Z','2026-12-13T07:59:59Z','2026-12-13T08:00:00Z']]
            self.assertEqual(build.window_rows(a,7),a[1:3])
    def test_rounding(self):
        hist=[dict(result='won',pl=27.6151),dict(result='lost',pl=-1),dict(result='push',pl=0)]
        s=dict(w=1,l=1,p=1,units=26.61)
        prof=dict(overview={'net':26.62},curve=build.curve(hist))
        build.reconcile_display(s,prof,hist)
        self.assertEqual([s['units'],prof['curve'][-1],prof['overview']['net']],[26.62]*3)
        self.assertEqual(s['roi'],round(26.6151*50,2))
        self.assertEqual(s['roi'],prof['overview']['roi'])
    def test_identity(self):
        with patch.dict(build.PREVIEW,names={}),patch.object(build,'load_names',return_value={'x':['x','sample'],'bad':['x']}):
            self.assertEqual(build.name_for('x'),('@sample','X',None))
            self.assertIsNone(build.name_for('bad'))
            self.assertIsNone(build.name_for('absent'))
if __name__=='__main__':unittest.main()

