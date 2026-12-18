import os
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from tools import hwd_sandbox as sandbox

class Sandbox(unittest.TestCase):
    def test_store_round_trip(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/'fixture.dpapi'
            dummy='sk_test_'+'z'*32
            sandbox.store(dummy,path)
            self.assertNotIn(dummy.encode(),path.read_bytes())
            self.assertEqual(sandbox.load(path),dummy)
            for v in ['','sk_live_'+'x'*40,'pk_test_'+'x'*32,'bad']:
                with self.assertRaises(ValueError):sandbox.store(v,path)
                self.assertEqual(sandbox.load(path),dummy)

    def test_no_run_without_sandbox(self):
        with patch.object(sandbox,'load',return_value=''),patch.object(sandbox.sys,'argv',['tool','run']),patch.object(sandbox.subprocess,'run') as launch:
            with self.assertRaises(SystemExit):sandbox.main()
            launch.assert_not_called()

    def test_minimal_environment(self):
        with patch.object(sandbox,'load',return_value='sk_test_'+'x'*28),patch.object(sandbox.sys,'argv',['tool','run']),patch.dict(os.environ,{'STRIPE_SECRET_KEY':'fixture','BREVO_API_KEY':'fixture'}),patch.object(sandbox.subprocess,'run') as launch:
            launch.return_value.stdout='0 passed, 0 failed (Stripe test mode)'
            launch.return_value.returncode=0
            with patch('builtins.print'),self.assertRaises(SystemExit) as outcome:sandbox.main()
            self.assertNotEqual(outcome.exception.code,0)  # a zero-test run is never clearance
            env=launch.call_args.kwargs['env']
            self.assertNotIn('STRIPE_SECRET_KEY',env)
            self.assertNotIn('BREVO_API_KEY',env)
