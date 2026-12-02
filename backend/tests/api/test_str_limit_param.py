"""Test the new limit parameter for STR invoice search"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

import json
from unittest.mock import patch

from db_availability import database_available
from flask import Flask

from src.str_invoice_routes import str_invoice_bp

pytestmark = [pytest.mark.api]

# This asserts against REAL booking data (default limit 20, limit=all returns
# MANY) for a specific tenant. It therefore needs BOTH a populated MySQL AND an
# explicit opt-in — a bare `database_available()` is evaluated at COLLECTION time
# and is order-dependent (importing `src.app` loads `.env` and flips DB reachability
# mid-run). Gate on the opt-in so the suite is deterministic; set
# RUN_LIVE_STR_LIMIT_TEST=1 against a populated DB to run it (steering 42).
if os.environ.get("RUN_LIVE_STR_LIMIT_TEST") != "1" or not database_available():
    pytest.skip(
        "live-data STR limit test — needs a populated MySQL and "
        "RUN_LIVE_STR_LIMIT_TEST=1 (see the #database skill / steering 42)",
        allow_module_level=True,
    )


@pytest.fixture(autouse=True)
def _authenticated_caller():
    """Authenticate the requests (the route is @cognito_required + @tenant_required)."""
    with patch("auth.cognito_utils.extract_user_credentials",
               return_value=("test@example.com", ["STR_CRUD"], None)), \
         patch("auth.tenant_context.get_current_tenant", return_value="PeterPrive"), \
         patch("auth.tenant_context.get_user_tenants", return_value=["PeterPrive"]), \
         patch("auth.tenant_context.validate_tenant_access", return_value=(True, None)):
        yield

def test_limit_parameter():
    """Test the limit parameter functionality"""
    app = Flask(__name__)
    app.register_blueprint(str_invoice_bp, url_prefix='/api/str-invoice')
    
    with app.test_client() as client:
        print("\n=== Testing STR Invoice Limit Parameter ===\n")
        
        # Test 1: Default limit (20)
        print("1. Testing default limit (should return max 20)...")
        response = client.get('/api/str-invoice/search-booking?query=a')
        data = json.loads(response.data)
        print(f"   Results: {len(data.get('bookings', []))} bookings")
        assert len(data.get('bookings', [])) <= 20, "Default limit should be 20"
        print("   ✓ Default limit works\n")
        
        # Test 2: Custom limit
        print("2. Testing custom limit=5...")
        response = client.get('/api/str-invoice/search-booking?query=a&limit=5')
        data = json.loads(response.data)
        print(f"   Results: {len(data.get('bookings', []))} bookings")
        assert len(data.get('bookings', [])) <= 5, "Custom limit should be 5"
        print("   ✓ Custom limit works\n")
        
        # Test 3: No limit (all results)
        print("3. Testing limit=all (should return ALL bookings)...")
        response = client.get('/api/str-invoice/search-booking?query=%20&limit=all')
        data = json.loads(response.data)
        count = len(data.get('bookings', []))
        print(f"   Results: {count} bookings")
        assert count > 20, f"Should return more than 20 bookings, got {count}"
        print(f"   ✓ No limit works - returned {count} bookings\n")
        
        # Test 4: limit=0 (same as all)
        print("4. Testing limit=0 (should return ALL bookings)...")
        response = client.get('/api/str-invoice/search-booking?query=%20&limit=0')
        data = json.loads(response.data)
        count2 = len(data.get('bookings', []))
        print(f"   Results: {count2} bookings")
        assert count2 == count, "limit=0 should return same as limit=all"
        print(f"   ✓ limit=0 works - returned {count2} bookings\n")
        
        print("✅ All limit parameter tests passed!")
        print("\nSummary:")
        print("  - Default limit: 20 bookings max")
        print("  - Custom limit: Works as expected")
        print(f"  - No limit (all): Returns {count} bookings")
        print(f"  - Frontend can now load all {count} bookings on page load!")

if __name__ == '__main__':
    test_limit_parameter()
