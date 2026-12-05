"""Read-only check: which Tiger market-data permissions does this account hold, and does an overnight quote work yet?
Run:  python research/check_overnight_permission.py
Once it prints an overnight quote, send me the columns shown and I can build the nightly overnight logger (backlog #32-#34)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from datetime import datetime
from tiger_client import get_client_config
from tigeropen.quote.quote_client import QuoteClient

qc = QuoteClient(get_client_config())
print('Permissions held:')
for p in qc.get_quote_permission():
    exp = p.get('expire_at') if isinstance(p, dict) else getattr(p, 'expire_at', None)
    name = p.get('name') if isinstance(p, dict) else getattr(p, 'name', None)
    when = 'no expiry' if not exp or exp < 0 else datetime.fromtimestamp(exp / 1000).date().isoformat()
    print(f'  {name}  (expires: {when})')
print('\nOvernight quote test (NVDA, QQQ):')
try:
    print(qc.get_quote_overnight(['NVDA', 'QQQ']).to_string())
except Exception as e:
    print(f'  not working yet: {type(e).__name__}: {str(e)[:200]}')
