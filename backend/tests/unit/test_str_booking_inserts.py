"""Unit tests for the STR booking-insert and BnB-aggregation mixins (task 11).

``str_bookings_insert.STRBookingInsertMixin`` (bnb / bnbplanned / bnbfuture row mapping) and
``str_bnb_aggregation.STRBnbAggregationMixin`` (the aggregate + its DDL guard) were split out
of ``STRDatabase`` and had no test naming them. They are money paths: the contract worth
pinning is the ROW MAP (which dict key lands in which column), the tenant value on every
statement, the dedupe-on-reservationCode rule, and the DatabaseError -> 0 swallow.
"""

from db_exceptions import DatabaseError
from dialect_helpers import dialect
from str_bnb_aggregation import STRBnbAggregationMixin
from str_bookings_insert import STRBookingInsertMixin


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.closed = False

    def execute(self, sql, params=None):
        if self.connection.fail_on_execute:
            raise DatabaseError("boom")
        self.connection.calls.append((sql, params))

    def fetchall(self):
        return self.connection.rows

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, rows=None, fail_on_execute=False):
        self.calls = []
        self.rows = rows or []
        self.commits = 0
        self.cursors = []
        self.fail_on_execute = fail_on_execute

    def cursor(self, dictionary=False):
        cursor = FakeCursor(self)
        self.cursors.append(cursor)
        return cursor

    def commit(self):
        self.commits += 1


class Subject(STRBookingInsertMixin, STRBnbAggregationMixin):
    """The two mixins with only the seams they require."""

    def __init__(self, connection, existing_codes=None):
        self.connection = connection
        self._existing = set(existing_codes or [])
        self.last_lookup = None

    def get_existing_reservation_codes_for_channel(self, channel, admin=None):
        self.last_lookup = (channel, admin)
        return self._existing


BOOKING = {
    "sourceFile": "f.csv",
    "channel": "Airbnb",
    "listing": "Villa",
    "checkinDate": "2026-01-01",
    "checkoutDate": "2026-01-05",
    "nights": 4,
    "guests": 2,
    "amountGross": 400.0,
    "amountNett": 380.0,
    "amountChannelFee": 20.0,
    "amountTouristTax": 0.0,
    "amountVat": 0.0,
    "guestName": "Guest",
    "phone": "",
    "reservationCode": "R2",
    "reservationDate": "2025-12-01",
    "status": "confirmed",
    "pricePerNight": 100.0,
    "daysBeforeReservation": 30,
    "addInfo": "",
    "year": 2026,
    "q": 1,
    "m": 1,
    "country": "NL",
    "administration": "tenantA",
}


class TestInsertRealisedBookings:
    def test_empty_input_writes_nothing(self):
        conn = FakeConnection()
        assert Subject(conn).insert_realised_bookings([]) == 0
        assert conn.calls == [] and conn.commits == 0

    def test_row_map_puts_administration_last(self):
        conn = FakeConnection()
        assert Subject(conn).insert_realised_bookings([BOOKING]) == 1
        # The method checks the live table structure first, then INSERTs.
        assert conn.calls[0][0].strip() == dialect.describe_table("bnb").strip()
        sql, params = next(c for c in conn.calls if "INSERT INTO bnb " in c[0])
        assert "INSERT INTO bnb" in sql
        assert len(params) == 25
        assert params[14] == "R2"  # reservationCode column position
        assert params[24] == "tenantA"  # administration is the trailing tenant key
        assert conn.commits == 1

    def test_duplicate_reservation_code_is_skipped(self):
        conn = FakeConnection()
        subject = Subject(conn, existing_codes={"R2"})
        assert subject.insert_realised_bookings([BOOKING]) == 0
        assert conn.calls == []
        # The lookup carries the booking's administration (tenant scoping).
        assert subject.last_lookup == ("Airbnb", "tenantA")

    def test_only_the_new_bookings_are_inserted(self):
        conn = FakeConnection()
        second = {**BOOKING, "reservationCode": "R3"}
        assert (
            Subject(conn, existing_codes={"R2"}).insert_realised_bookings(
                [BOOKING, second]
            )
            == 1
        )
        _, params = next(c for c in conn.calls if "INSERT INTO bnb " in c[0])
        assert params[14] == "R3"

    def test_database_error_is_swallowed_as_zero(self):
        conn = FakeConnection(fail_on_execute=True)
        assert Subject(conn).insert_realised_bookings([BOOKING]) == 0
        assert conn.commits == 0


class TestInsertPlannedBookings:
    def test_empty_input_closes_the_cursor_and_returns_zero(self):
        conn = FakeConnection()
        assert Subject(conn).insert_planned_bookings([]) == 0
        assert conn.calls == []
        assert conn.cursors and conn.cursors[0].closed is True

    def test_delete_then_insert_with_the_tenant_key(self):
        conn = FakeConnection()
        assert Subject(conn).insert_planned_bookings([BOOKING]) == 1
        delete_sql, delete_params = conn.calls[0]
        insert_sql, insert_params = conn.calls[1]
        assert "DELETE FROM bnbplanned" in delete_sql
        assert delete_params == ("Airbnb", "Villa", "tenantA")
        assert "INSERT INTO bnbplanned" in insert_sql
        assert insert_params[24] == "tenantA"
        assert conn.commits == 1


class TestInsertFutureSummary:
    def test_empty_input_writes_nothing(self):
        conn = FakeConnection()
        assert Subject(conn).insert_future_summary([]) == 0
        assert conn.calls == []

    def test_summary_columns(self):
        conn = FakeConnection()
        row = {
            "channel": "Airbnb",
            "listing": "Villa",
            "amount": 100.0,
            "items": 2,
            "date": "2026-02-01",
        }
        assert Subject(conn).insert_future_summary([row]) == 1
        sql, params = conn.calls[0]
        assert "INSERT INTO bnbfuture" in sql
        assert params == ("Airbnb", "Villa", 100.0, 2, "2026-02-01")


class TestBnbTableStructure:
    def test_reports_the_column_names(self):
        conn = FakeConnection(rows=[("channel",), ("amount",)])
        assert Subject(conn).check_bnb_table_structure() == ["channel", "amount"]
        assert conn.calls[0][0].strip() == dialect.describe_table("bnb").strip()

    def test_database_error_reports_an_empty_structure(self):
        conn = FakeConnection(fail_on_execute=True)
        assert Subject(conn).check_bnb_table_structure() == []
