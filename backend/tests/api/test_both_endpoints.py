"""
Live-server debug script comparing the two Revolut balance endpoints.

NOT a contract test: it drives a real Flask dev server on :5000, asserts nothing
(it only prints), and dumps JSON into the CWD. It is kept for manual use, but it
must not fail CI — where no server is listening — so the module self-skips via a
BOUNDED socket probe, mirroring ``backend/tests/db_availability.py``'s convention
that a missing environment SKIPS LOUDLY instead of failing (steering 42;
code-quality-fixes-2026-12-01 task 24 — CI surfaced this file as 2 failed).

To run it for real: start the backend (``flask run`` on :5000), then
``python -m pytest tests/api/test_both_endpoints.py -s``.
"""
import json
import socket

import pytest
import requests

BASE_URL = "http://localhost:5000"


def _live_server_available(host: str = "127.0.0.1", port: int = 5000) -> bool:
    """Return True iff something is listening on the dev-server port.

    The probe is capped at 2s so a black-holed host can never burn the job's
    wall-clock (a hang is worse than a failure in CI).
    """
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


if not _live_server_available():
    pytest.skip(
        "needs a live Flask dev server on :5000 (start the backend first)",
        allow_module_level=True,
    )

def test_debug_endpoint():
    """Test the debug endpoint (first 10 transactions)"""
    print("\n=== TESTING DEBUG ENDPOINT ===")
    url = f"{BASE_URL}/api/banking/check-revolut-balance-debug"
    params = {
        'iban': 'NL08REVO7549383472',
        'account_code': '1022',
        'start_date': '2025-05-01',
        'expected_balance': '262.54'
    }
    
    response = requests.get(url, params=params)
    print(f"Status: {response.status_code}")
    
    if response.status_code == 200:
        data = response.json()
        print(f"Total transactions: {data.get('total_transactions')}")
        print(f"\nFirst 10 transactions:")
        for tx in data.get('first_10_transactions', [])[:10]:
            print(f"  ID: {tx['id']}, Date: {tx['transaction_date']}, "
                  f"Desc: {tx['description'][:30]}, "
                  f"Calc: {tx['calculated_balance']}, Ref3: {tx['ref3_balance']}, "
                  f"Discrepancy: {tx['discrepancy']}")
        
        # Save to file
        with open('revolut_debug_new.json', 'w') as f:
            json.dump(data, f, indent=2)
        print("\nSaved to revolut_debug_new.json")
    else:
        print(f"Error: {response.text}")

def test_full_endpoint():
    """Test the full endpoint (gaps only)"""
    print("\n=== TESTING FULL ENDPOINT ===")
    url = f"{BASE_URL}/api/banking/check-revolut-balance"
    params = {
        'iban': 'NL08REVO7549383472',
        'account_code': '1022',
        'start_date': '2025-05-01',
        'expected_balance': '262.54'
    }
    
    response = requests.get(url, params=params)
    print(f"Status: {response.status_code}")
    
    if response.status_code == 200:
        data = response.json()
        print(f"Total transactions: {data.get('total_transactions')}")
        print(f"Balance gaps found: {data.get('balance_gaps_found')}")
        print(f"Final discrepancy: {data.get('final_discrepancy')}")
        
        print(f"\nFirst 10 transactions with gaps:")
        for tx in data.get('transactions_with_gaps', [])[:10]:
            print(f"  ID: {tx['id']}, Date: {tx['transaction_date']}, "
                  f"Desc: {tx['description'][:30]}, "
                  f"Calc: {tx['calculated_balance']}, Ref3: {tx['ref3_balance']}, "
                  f"Discrepancy: {tx['discrepancy']}")
        
        # Save to file
        with open('revolut_gaps_new.json', 'w') as f:
            json.dump(data, f, indent=2)
        print("\nSaved to revolut_gaps_new.json")
    else:
        print(f"Error: {response.text}")

if __name__ == '__main__':
    test_debug_endpoint()
    test_full_endpoint()
