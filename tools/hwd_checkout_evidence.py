"""Individually reviewed 2026-12-30 Stripe session fingerprints. Never infer QA from timing alone."""
from hashlib import sha256

# Four lifetime/monthly pairs matched browser receipts, four remain unresolved.
# Three later probes belong to this audit. Only exact, still-anonymous starts qualify.
REVIEW = {
    "28c5446987ee2ab2d7644d449a336bc6ceff2974b8c913c7001c851f8c205d03": "unclassified_pair",  # 2026-12-18T09:33:58+00:00
    "aa7f1d449acf93cecc6b401e1ce676cbe824783bc0fa27200603d59ff449ad77": "unclassified_pair",  # 2026-12-18T09:33:58+00:00
    "7957743d8229efdabce5836a2f6e306ca9213efdbc9761ea4f2d71b0d0bb7b40": "unclassified_pair",  # 2026-12-30T12:12:49+00:00
    "20c5d35ff0b030c3bb06c680c6bc15c8efb0da9629b8f691b100417b9604d782": "unclassified_pair",  # 2026-12-30T12:12:46+00:00
    "ac608feec0bf25e35ce6f5ec94c2953e9da0a8297bb15077f5b9d98926c6e74d": "unclassified_pair",  # 2026-12-30T12:13:08+00:00
    "f440d00f12a765898747202f3d7c05e5e5568628404ace4953ecc22aaf163eb2": "unclassified_pair",  # 2026-12-30T12:13:05+00:00
    "4993e4a3cbc28e6c3aa64ca4e9cc760b969fe65a7fe2ddd3ae2b7ecf90aa8c63": "unclassified_pair",  # 2026-12-30T12:13:57+00:00
    "9ee573df5f74a2ac9306344765371e6830ff69e542e859c265e1d749d39827a1": "unclassified_pair",  # 2026-12-30T12:13:57+00:00
    "b9c9dd1e5fa2f31b5005528b2d707a1ff63faec270ec1aa0eb72c0d2d7418fdc": "verified_test",  # 2026-12-30T12:15:24+00:00
    "81daf8ccafd649ec7ea5107c7877b517fa5d276b7907a53ade234d4560aa73f4": "verified_test",  # 2026-12-30T12:15:13+00:00
    "5343d768a5d2025861e23ddd8c01f13df5653976fdcf63d2044105fb2f72beb6": "verified_test",  # 2026-12-30T12:15:50+00:00
    "04e695aa5a66f661bc5a099512243cece92281a936b72b4f547516c7277b20de": "verified_test",  # 2026-12-30T12:15:44+00:00
    "7f8ecffd07eea7829348e14d12f6d9065854ac8647f40365154e5ff84fc0ddef": "verified_test",  # 2026-12-30T12:25:51+00:00
    "f6da6c8d2cd6f086152f0329ca47e89202918055ae3e50c99ec8fec1f1d8b892": "verified_test",  # 2026-12-30T12:25:41+00:00
    "9e2f6ed26912772ef8e66b50f7876471c77ae1a9afd2fb305f9f7d328438f943": "verified_test",  # 2026-12-30T12:26:18+00:00
    "a061165c9cf488e420c046d4fad13ea5b94bcd28bf16a8656cc2b4c4063d586b": "verified_test",  # 2026-12-30T12:26:11+00:00
    "6592238c6bc65afb661e6d607ebe279f376b1bef117c75fde9e78638c70e0898": "audit_probe",  # 2026-12-30T17:55:49+00:00
    "ccd0f0f2989c0da39678e46545a547552adf97e8079beecd7cb3cf228a9b66b4": "audit_probe",  # 2026-12-30T17:40:04+00:00
    "6dcb24594079492541e7946d00bed539dcfc5320b58473ee876fb38b5ad01b78": "audit_probe",  # 2026-12-30T17:39:55+00:00
}


def reviewed_sessions(sessions):
    included = []
    excluded = {}
    for c in sessions:
        label = REVIEW.get(sha256(c['id'].encode()).hexdigest())
        if (label and c.get('status') in ('open', 'expired') and c.get('payment_status') == 'unpaid'
                and not any(c.get(key) for key in ('payment_intent', 'customer', 'customer_details',
                                                  'customer_email', 'subscription'))):
            excluded[label] = excluded.get(label, 0) + 1
        else:
            included.append(c)
    return included, excluded
