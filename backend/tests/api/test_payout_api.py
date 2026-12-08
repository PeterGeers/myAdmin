"""
Test suite for Payout CSV import API endpoint
"""
import os
import sys

import pytest

# Add src directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'src')))

from db_availability import database_available

from database import DatabaseManager
from str_database import STRDatabase
from str_processor import STRProcessor

# These tests MUTATE a real database (insert into `bnb`, then DELETE those rows
# again) and assert against the stored amounts. Mirroring
# tests/api/test_str_limit_param.py, they need BOTH a reachable MySQL AND an
# explicit opt-in: a dev box that merely happens to run MySQL must not silently
# mutate whatever database happens to be configured, and CI (no DB at all — the
# nightly job has no MySQL service) skips loudly instead of ERRORing at setup.
# Set RUN_LIVE_STR_PAYOUT_TEST=1 against a populated test database to run them
# (steering 42 / the #database skill).
_LIVE_DB = os.environ.get("RUN_LIVE_STR_PAYOUT_TEST") == "1" and database_available()


# The tenant every fixture row / assertion is scoped to (R16 / task 17: the payout
# import is tenant-scoped, so the live test must live inside one tenant).
TEST_TENANT = "test-payout-tenant"


@pytest.fixture
def sample_payout_csv():
    """Create sample Payout CSV content"""
    csv_content = """Type/Transaction type,Reference number,Check-in date,Check-out date,Room nights,Gross amount,Commission,Payments Service Fee,Tax/VAT
Reservation,1234567890,2025-01-15,2025-01-18,3,450.00,-45.00,-5.00,7.50
Reservation,9876543210,2025-01-20,2025-01-25,5,750.00,-75.00,-8.00,12.50
Reservation,1111111111,2025-02-01,2025-02-05,4,600.00,-60.00,-6.50,10.00
Payout,,,,,550.00,,,
"""
    return csv_content


@pytest.fixture
def setup_test_bookings():
    """Setup test bookings in a REAL database (SKIPS without one — see _LIVE_DB)."""
    if not _LIVE_DB:
        pytest.skip(
            "live-data payout test — needs a populated MySQL and "
            "RUN_LIVE_STR_PAYOUT_TEST=1 (see the #database skill / steering 42)"
        )
    db = DatabaseManager()
    str_db = STRDatabase()
    
    # Insert test bookings that will be updated by payout
    test_bookings = [
        {
            'sourceFile': 'test_booking.xlsx',
            'channel': 'booking.com',
            'listing': 'Green Studio',
            'checkinDate': '2025-01-15',
            'checkoutDate': '2025-01-18',
            'nights': 3,
            'guests': 2,
            'amountGross': 400.00,  # Will be updated to 450.00
            'amountChannelFee': 40.00,  # Will be updated
            'amountVat': 33.03,  # Will be recalculated
            'amountTouristTax': 22.00,  # Will be recalculated
            'amountNett': 304.97,  # Will be recalculated
            'guestName': 'Test Guest 1',
            'phone': '',
            'reservationCode': '1234567890',
            'administration': TEST_TENANT,
            'reservationDate': '2025-01-01',
            'status': 'realised',
            'pricePerNight': 101.66,
            'daysBeforeReservation': 14,
            'addInfo': '',
            'year': 2025,
            'q': 1,
            'm': 1
        },
        {
            'sourceFile': 'test_booking.xlsx',
            'channel': 'booking.com',
            'listing': 'Red Studio',
            'checkinDate': '2025-01-20',
            'checkoutDate': '2025-01-25',
            'nights': 5,
            'guests': 2,
            'amountGross': 700.00,  # Will be updated to 750.00
            'amountChannelFee': 70.00,  # Will be updated
            'amountVat': 57.85,  # Will be recalculated
            'amountTouristTax': 36.50,  # Will be recalculated
            'amountNett': 535.65,  # Will be recalculated
            'guestName': 'Test Guest 2',
            'phone': '',
            'reservationCode': '9876543210',
            'administration': TEST_TENANT,
            'reservationDate': '2025-01-05',
            'status': 'realised',
            'pricePerNight': 107.13,
            'daysBeforeReservation': 15,
            'addInfo': '',
            'year': 2025,
            'q': 1,
            'm': 1
        }
    ]
    
    # Insert bookings
    inserted = str_db.insert_realised_bookings(test_bookings)
    print(f"Setup: Inserted {inserted} test bookings")
    
    yield
    
    # Cleanup - delete test bookings
    try:
        db.execute_query(
            "DELETE FROM bnb WHERE reservationCode IN ('1234567890', '9876543210', '1111111111', '2026123456')",
            fetch=False,
            commit=True
        )
        print("Cleanup: Deleted test bookings")
    except Exception as e:
        print(f"Cleanup error: {e}")


def test_payout_processing_and_database_update(sample_payout_csv, setup_test_bookings, tmp_path):
    """Test complete Payout CSV processing and database update flow"""
    # Write CSV to temp file
    csv_file = tmp_path / "Payout_from_2025-01-01_until_2025-01-31.csv"
    csv_file.write_text(sample_payout_csv)
    
    # Process the Payout CSV
    str_processor = STRProcessor()
    payout_result = str_processor._process_booking_payout(str(csv_file))
    
    # Verify processing results
    assert payout_result['summary']['total_rows'] == 4  # 3 reservations + 1 payout line
    assert payout_result['summary']['reservation_rows'] == 3
    assert payout_result['summary']['updated_count'] == 3
    assert len(payout_result['updates']) == 3
    
    # Update database
    str_db = STRDatabase()
    update_result = str_db.update_from_payout(payout_result['updates'], TEST_TENANT)
    
    # Verify database update results
    assert update_result['updated'] == 2  # Only 2 found in database
    assert len(update_result['not_found']) == 1  # 1111111111 not in database
    assert '1111111111' in update_result['not_found']
    
    # Verify database was actually updated
    db = DatabaseManager()
    
    # Check first booking
    result1 = db.execute_query(f"SELECT * FROM bnb WHERE reservationCode = '1234567890' AND administration = '{TEST_TENANT}'")
    booking1 = result1[0] if result1 else None
    
    assert booking1 is not None
    assert float(booking1['amountGross']) == 450.00  # Updated from 400.00
    assert float(booking1['amountChannelFee']) == 50.00  # abs(-45) + abs(-5)
    assert 'PAYOUT_' in booking1['sourceFile']  # Source file updated
    
    # Check second booking
    result2 = db.execute_query(f"SELECT * FROM bnb WHERE reservationCode = '9876543210' AND administration = '{TEST_TENANT}'")
    booking2 = result2[0] if result2 else None
    
    assert booking2 is not None
    assert float(booking2['amountGross']) == 750.00  # Updated from 700.00
    assert float(booking2['amountChannelFee']) == 83.00  # abs(-75) + abs(-8)


def test_payout_vat_calculation_2025(sample_payout_csv, setup_test_bookings, tmp_path):
    """Test VAT calculation for 2025 bookings (9% rate)"""
    # Write CSV to temp file
    csv_file = tmp_path / "Payout_from_2025-01-01_until_2025-01-31.csv"
    csv_file.write_text(sample_payout_csv)
    
    # Process and update
    str_processor = STRProcessor()
    payout_result = str_processor._process_booking_payout(str(csv_file))
    
    str_db = STRDatabase()
    str_db.update_from_payout(payout_result['updates'], TEST_TENANT)
    
    # Verify VAT calculation (9% for 2025)
    db = DatabaseManager()
    
    result = db.execute_query(f"SELECT * FROM bnb WHERE reservationCode = '1234567890' AND administration = '{TEST_TENANT}'")
    booking = result[0] if result else None
    
    # VAT should be calculated as: (450 / 109) * 9 = 37.16
    expected_vat = round((450.00 / 109) * 9, 2)
    assert float(booking['amountVat']) == expected_vat


def test_payout_vat_calculation_2026(setup_test_bookings, tmp_path):
    """Test VAT calculation for 2026 bookings (21% rate)"""
    # First insert a 2026 booking
    db = DatabaseManager()
    str_db = STRDatabase()
    
    booking_2026 = {
        'sourceFile': 'test_booking.xlsx',
        'channel': 'booking.com',
        'listing': 'Green Studio',
        'checkinDate': '2026-02-15',
        'checkoutDate': '2026-02-18',
        'nights': 3,
        'guests': 2,
        'amountGross': 400.00,
        'amountChannelFee': 40.00,
        'amountVat': 33.03,
        'amountTouristTax': 22.00,
        'amountNett': 304.97,
        'guestName': 'Test Guest 2026',
        'phone': '',
        'reservationCode': '2026123456',
            'administration': TEST_TENANT,
        'reservationDate': '2026-01-01',
        'status': 'realised',
        'pricePerNight': 101.66,
        'daysBeforeReservation': 45,
        'addInfo': '',
        'year': 2026,
        'q': 1,
        'm': 2
    }
    
    str_db.insert_realised_bookings([booking_2026])
    
    # Create Payout CSV with 2026 booking
    csv_content = """Type/Transaction type,Reference number,Check-in date,Check-out date,Room nights,Gross amount,Commission,Payments Service Fee,Tax/VAT
Reservation,2026123456,2026-02-15,2026-02-18,3,450.00,-45.00,-5.00,7.50
"""
    
    csv_file = tmp_path / "Payout_from_2026-02-01_until_2026-02-28.csv"
    csv_file.write_text(csv_content)
    
    # Process and update
    str_processor = STRProcessor()
    payout_result = str_processor._process_booking_payout(str(csv_file))
    
    str_db.update_from_payout(payout_result['updates'], TEST_TENANT)
    
    # Verify VAT calculation (21% for 2026)
    result = db.execute_query(f"SELECT * FROM bnb WHERE reservationCode = '2026123456' AND administration = '{TEST_TENANT}'")
    booking = result[0] if result else None
    
    # VAT should be calculated as: (450 / 121) * 21 = 78.10
    expected_vat = round((450.00 / 121) * 21, 2)
    assert float(booking['amountVat']) == expected_vat


def test_payout_tourist_tax_calculation(sample_payout_csv, setup_test_bookings, tmp_path):
    """Test tourist tax calculation from payout data"""
    # Write CSV to temp file
    csv_file = tmp_path / "Payout_from_2025-01-01_until_2025-01-31.csv"
    csv_file.write_text(sample_payout_csv)
    
    # Process and update
    str_processor = STRProcessor()
    payout_result = str_processor._process_booking_payout(str(csv_file))
    
    str_db = STRDatabase()
    str_db.update_from_payout(payout_result['updates'], TEST_TENANT)
    
    # Verify tourist tax calculation
    db = DatabaseManager()
    
    result = db.execute_query(f"SELECT * FROM bnb WHERE reservationCode = '1234567890' AND administration = '{TEST_TENANT}'")
    booking = result[0] if result else None
    
    # Tourist tax calculation:
    # 1. VAT-exclusive amount = 450 - 37.16 = 412.84
    # 2. Tourist tax = (412.84 / 106.02) * 6.02 = 23.43
    vat = round((450.00 / 109) * 9, 2)
    vat_exclusive = 450.00 - vat
    expected_tourist_tax = round((vat_exclusive / 106.02) * 6.02, 2)
    
    assert float(booking['amountTouristTax']) == expected_tourist_tax


def test_payout_empty_csv(tmp_path):
    """Test processing empty Payout CSV"""
    csv_content = """Type/Transaction type,Reference number,Check-in date,Check-out date,Room nights,Gross amount,Commission,Payments Service Fee,Tax/VAT
"""
    
    csv_file = tmp_path / "Payout_from_2025-01-01_until_2025-01-31.csv"
    csv_file.write_text(csv_content)
    
    str_processor = STRProcessor()
    payout_result = str_processor._process_booking_payout(str(csv_file))
    
    assert payout_result['summary']['reservation_rows'] == 0
    assert payout_result['summary']['updated_count'] == 0
    assert len(payout_result['updates']) == 0


if __name__ == '__main__':
    pytest.main([__file__, '-v'])

