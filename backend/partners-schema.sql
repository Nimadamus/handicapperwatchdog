-- Handicapper Watchdog Native Partner Program (D1 / SQLite)
-- Append-only financial ledger; corrections are negative adjustment rows, never edits.
-- Never store tax ID numbers (SSN/EIN/TIN) in this database.

CREATE TABLE IF NOT EXISTS partners (
  id TEXT PRIMARY KEY,
  code TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  email_norm TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'active', 'paused')),
  country TEXT NOT NULL DEFAULT 'US',
  tax_form_status TEXT NOT NULL DEFAULT 'missing' CHECK (tax_form_status IN ('missing', 'w9', 'w8ben')),
  payout_method_ref TEXT DEFAULT '',
  card_fingerprints TEXT NOT NULL DEFAULT '[]',
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS partner_clicks (
  id TEXT PRIMARY KEY,
  partner_id TEXT NOT NULL REFERENCES partners(id),
  code TEXT NOT NULL,
  landing_path TEXT NOT NULL DEFAULT '/',
  visitor_hash TEXT NOT NULL DEFAULT '',
  ip_hash TEXT NOT NULL DEFAULT '',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_partner_clicks_partner ON partner_clicks(partner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_partner_clicks_ip ON partner_clicks(partner_id, ip_hash, created_at DESC);

CREATE TABLE IF NOT EXISTS partner_referrals (
  id TEXT PRIMARY KEY,
  partner_id TEXT NOT NULL REFERENCES partners(id),
  customer_id TEXT NOT NULL,
  subscription_id TEXT NOT NULL UNIQUE,
  buyer_account_id TEXT DEFAULT '',
  buyer_email_norm TEXT NOT NULL DEFAULT '',
  card_fingerprint TEXT DEFAULT '',
  source TEXT NOT NULL CHECK (source IN ('link', 'code')),
  click_id TEXT DEFAULT '',
  plan TEXT NOT NULL DEFAULT 'monthly',
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'canceled', 'blocked_self', 'flagged')),
  flag_reason TEXT DEFAULT '',
  created_at INTEGER NOT NULL,
  canceled_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_partner_referrals_partner ON partner_referrals(partner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_partner_referrals_customer ON partner_referrals(customer_id);

CREATE TABLE IF NOT EXISTS partner_ledger (
  id TEXT PRIMARY KEY,
  partner_id TEXT NOT NULL REFERENCES partners(id),
  referral_id TEXT REFERENCES partner_referrals(id),
  type TEXT NOT NULL CHECK (type IN ('commission', 'refund', 'dispute_hold', 'dispute_won', 'dispute_lost', 'adjustment')),
  amount_cents INTEGER NOT NULL,
  currency TEXT NOT NULL DEFAULT 'usd',
  invoice_id TEXT DEFAULT '',
  payment_intent_id TEXT DEFAULT '',
  charge_id TEXT DEFAULT '',
  stripe_event_id TEXT NOT NULL,
  available_at INTEGER NOT NULL,
  payout_id TEXT REFERENCES partner_payouts(id),
  note TEXT DEFAULT '',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_partner_ledger_partner ON partner_ledger(partner_id, available_at, payout_id);
CREATE INDEX IF NOT EXISTS idx_partner_ledger_charge ON partner_ledger(charge_id);
CREATE INDEX IF NOT EXISTS idx_partner_ledger_pi ON partner_ledger(payment_intent_id);
CREATE INDEX IF NOT EXISTS idx_partner_ledger_invoice ON partner_ledger(invoice_id);

CREATE TABLE IF NOT EXISTS partner_payouts (
  id TEXT PRIMARY KEY,
  partner_id TEXT NOT NULL REFERENCES partners(id),
  amount_cents INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'paid' CHECK (status IN ('paid', 'void')),
  method TEXT NOT NULL DEFAULT '',
  reference TEXT NOT NULL DEFAULT '',
  paid_at INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_partner_payouts_partner ON partner_payouts(partner_id, paid_at DESC);

CREATE TABLE IF NOT EXISTS partner_processed_events (
  stripe_event_id TEXT PRIMARY KEY,
  event_type TEXT NOT NULL,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS partner_login_tokens (
  token_hash TEXT PRIMARY KEY,
  partner_id TEXT NOT NULL REFERENCES partners(id),
  expires_at INTEGER NOT NULL,
  used_at INTEGER,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS partner_audit_log (
  id TEXT PRIMARY KEY,
  admin_actor TEXT NOT NULL,
  action TEXT NOT NULL,
  target TEXT NOT NULL,
  before_json TEXT DEFAULT '',
  after_json TEXT DEFAULT '',
  created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_partner_audit_created ON partner_audit_log(created_at DESC);
