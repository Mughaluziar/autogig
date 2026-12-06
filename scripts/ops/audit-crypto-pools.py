"""Independent read-only replay of the simulated crypto-pool journal."""
import os
from collections import defaultdict
from pymongo import MongoClient

uri = os.environ.get('AUDIT_MONGODB_URI')
name = os.environ.get('AUDIT_MONGODB_DB')
if not uri or not name:
    raise SystemExit('Set AUDIT_MONGODB_URI and AUDIT_MONGODB_DB')
db = MongoClient(uri, serverSelectionTimeoutMS=5000)[name]
entries = list(db.capital_journal.find({}, {'_id': 1, 'seq': 1, 'lines': 1, 'settlement': 1, 'idem': 1}).sort('_id', 1))
bal = defaultdict(lambda: defaultdict(int))
seen_idem = set()
for expected, entry in enumerate(entries, 1):
    assert entry['_id'] == expected and entry['seq'] == expected, ('journal sequence', expected, entry['_id'])
    assert entry['settlement'] == 'simulated', ('unexpected settlement', expected)
    idem = entry.get('idem')
    if idem:
        assert idem not in seen_idem, ('duplicate idempotency key', idem)
        seen_idem.add(idem)
    totals = defaultdict(int)
    for line in entry['lines']:
        assert isinstance(line['amount'], int) and not isinstance(line['amount'], bool)
        unit, account, amount = line['unit'], line['account'], line['amount']
        totals[unit] += amount
        bal[unit][account] += amount
    assert all(v == 0 for v in totals.values()), ('unbalanced entry', expected, dict(totals))
head = db.capital_head.find_one({'_id': 'head'}) or {'seq': 0, 'balances': {}}
assert head['seq'] == len(entries), ('stale head', head['seq'], len(entries))
for unit, accounts in bal.items():
    cached = head.get('balances', {}).get(unit, {})
    assert all(cached.get(a, 0) == v for a, v in accounts.items()), ('head mismatch', unit)
    assert all(accounts.get(a, 0) == v for a, v in cached.items()), ('head extra account', unit)
    assert sum(accounts.values()) == 0, ('unit imbalance', unit)
for slug in ('early_pay_usdc', 'marketplace_usdc'):
    prefix = f'cpool:{slug}:'
    own = {a: v for a, v in bal['USD'].items() if a.startswith(prefix)}
    assert sum(own.values()) == 0, ('pool imbalance', slug, own)
    cash, deployed, payable = (own.get(prefix + k, 0) for k in ('cash', 'deployed', 'payable'))
    assert cash >= 0 and cash + payable >= 0 and deployed >= 0, ('negative liquidity/assets', slug)
    shares = bal['CPSHARE']
    sp = f'cpshares:{slug}:'
    assert sum(v for a, v in shares.items() if a.startswith(sp)) == 0, ('share imbalance', slug)
    live = list(db.crypto_pool_payouts.find({'pool': slug, 'live': True}, {'status': 1, 'allocations': 1}))
    if not any(p.get('status') in ('declaring', 'paying') for p in live):
        unpaid = sum(a['amount_cents'] for p in live if p['status'] == 'pending_approval' for a in p['allocations'])
        assert -payable == unpaid, ('payout liability mismatch', slug, payable, unpaid)
    print(f'{slug}: NAV={cash + deployed + payable} cents, liquid={cash + payable}, shares={-shares.get(sp + "issued", 0)}, pool-sum={sum(own.values())}')
print(f'PASS: replayed {len(entries)} simulated journal entries; every entry, cached head, pool, share and payout liability reconciles')
