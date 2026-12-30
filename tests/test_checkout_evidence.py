"""The review list affects only the exact anonymous, unpaid Stripe sessions."""
import sys
from pathlib import Path
from hashlib import sha256
from collections import Counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from hwd_checkout_evidence import REVIEW, reviewed_sessions

assert Counter(REVIEW.values()) == {'verified_test': 8, 'unclassified_pair': 8, 'audit_probe': 3}
for label in set(REVIEW.values()):
    s = dict(id='fixture', status='open', payment_status='unpaid')
    with patch.dict(REVIEW, {sha256(b'fixture').hexdigest(): label}, clear=True):
        for state in ['expired', 'open']:
            assert reviewed_sessions([dict(s, status=state)]) == ([], {label: 1})
        for change in (dict(id='different'), dict(payment_status='paid'), dict(customer='customer'),
                       dict(payment_intent='intent'), dict(customer_details={'email': 'user@example.com'}),
                       dict(subscription='sub'), dict(status='complete'), dict(customer_email='user@example.com')):
            case = dict(s, **change)
            assert reviewed_sessions([case]) == ([case], {})
print('All three evidence classes preserve unrelated, identified, attempted and settled sessions')
