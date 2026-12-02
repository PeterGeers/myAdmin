"""Unit tests for the ``mutaties_cache`` sub-modules (loader / models / queries).

code-quality-fixes-2026-12-01 task 9 named ``mutaties_cache_loader``,
``mutaties_cache_models`` and ``mutaties_cache_queries`` as untested. The facets that matter
here are the ones a wrong implementation silently corrupts rather than crashes on:

- **cache invalidation / on-demand loading** — which years a refresh loads (open years + the
  last closed year for comparisons), and that an on-demand year appends to the tenant's frame
  instead of replacing it;
- **the money aggregation** — ``query_aangifte_ib`` cumulates balance-sheet (``VW='N'``) rows
  across years while P&L (``VW='Y'``) rows count for the target year ONLY, after the
  tenant-access filter. Getting that mask wrong changes a filed tax figure.

The real ``MutatiesCache`` (loader + queries mixed in, as in production) is driven over
in-memory DataFrames; no DB is touched.
"""

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from mutaties_cache import MutatiesCache
from mutaties_cache_models import TenantCacheEntry

_COLUMNS = [
    "Aangifte",
    "Amount",
    "Reknum",
    "AccountName",
    "Parent",
    "VW",
    "jaar",
    "administration",
]


def _frame(rows):
    return pd.DataFrame(rows, columns=_COLUMNS)


def _row(parent, aangifte, amount, *, vw="Y", jaar=2026, admin="t1", rekn="8000"):
    return {
        "Aangifte": aangifte,
        "Amount": amount,
        "Reknum": rekn,
        "AccountName": f"Account {rekn}",
        "Parent": parent,
        "VW": vw,
        "jaar": jaar,
        "administration": admin,
    }


@pytest.fixture
def cache():
    return MutatiesCache()


def _cursor_cm():
    cm = MagicMock()
    cm.__enter__.return_value = (MagicMock(), MagicMock())
    cm.__exit__.return_value = False
    return cm


# ============================================================================
# mutaties_cache_models.py
# ============================================================================


class TestTenantCacheEntry:
    def test_years_loaded_defaults_to_an_independent_empty_set(self):
        first = TenantCacheEntry(
            data=pd.DataFrame(), last_accessed=None, last_loaded=None
        )
        second = TenantCacheEntry(
            data=pd.DataFrame(), last_accessed=None, last_loaded=None
        )

        assert first.years_loaded == set()
        first.years_loaded.add(2026)
        # The dataclass must not share one mutable default across entries — a shared set
        # would make one tenant's loaded years leak into another's cache entry.
        assert second.years_loaded == set()


# ============================================================================
# mutaties_cache_loader.py — which years load, and append-not-replace
# ============================================================================


class TestYearsToLoad:
    def test_loads_every_open_year_plus_the_last_closed_year(self, cache):
        db = MagicMock()
        db.execute_query.side_effect = [
            [{"year": 2024}, {"year": 2023}],  # closed years, DESC
            [{"year": 2026}, {"year": 2025}, {"year": 2024}, {"year": 2023}],
        ]

        years = cache._get_years_to_load(db, tenant="t1")

        # 2026 + 2025 are open; 2024 is the last closed year kept for comparison.
        assert years == {2026, 2025, 2024}
        # The transaction-year query must be tenant-scoped.
        assert db.execute_query.call_args_list[1].kwargs["params"] == ["t1"]

    def test_no_transactions_loads_the_current_year(self, cache):
        db = MagicMock()
        db.execute_query.side_effect = [[], []]

        assert cache._get_years_to_load(db, tenant="t1") == {datetime.now().year}

    def test_all_years_closed_keeps_the_current_year_and_the_last_closed(self, cache):
        db = MagicMock()
        db.execute_query.side_effect = [
            [{"year": 2024}, {"year": 2023}],
            [{"year": 2024}, {"year": 2023}],
        ]

        assert cache._get_years_to_load(db, tenant="t1") == {
            datetime.now().year,
            2024,
        }

    def test_a_db_error_returns_an_empty_set_instead_of_raising(self, cache):
        db = MagicMock()
        db.execute_query.side_effect = RuntimeError("db down")

        assert cache._get_years_to_load(db, tenant="t1") == set()

    def test_legacy_call_does_not_filter_by_tenant(self, cache):
        db = MagicMock()
        db.execute_query.side_effect = [[], [{"year": 2026}]]

        assert cache._get_years_to_load(db) == {2026}
        assert db.execute_query.call_args_list[1].kwargs.get("params") is None


class TestRefresh:
    def test_refresh_builds_a_tenant_entry_and_converts_the_date_column(self, cache):
        db = MagicMock()
        db.get_cursor.return_value = _cursor_cm()
        raw = _frame([_row("Omzet", "3a", 125.5)])
        raw["TransactionDate"] = "2026-01-31"

        with (
            patch("mutaties_cache_loader._read_sql_safe", return_value=raw),
            patch.object(cache, "_get_years_to_load", return_value={2026}),
        ):
            cache._refresh(db, "t1")

        entry = cache._tenant_data["t1"]
        assert entry.years_loaded == {2026}
        assert len(entry.data) == 1
        assert pd.api.types.is_datetime64_any_dtype(entry.data["TransactionDate"])
        assert entry.last_loaded is not None

    def test_refresh_keeps_the_previous_entry_when_the_query_fails(self, cache):
        db = MagicMock()
        db.get_cursor.return_value = _cursor_cm()
        seeded = TenantCacheEntry(
            data=_frame([_row("Omzet", "3a", 1.0)]),
            last_accessed=datetime.now(),
            last_loaded=datetime.now(),
            years_loaded={2026},
        )
        cache._tenant_data["t1"] = seeded

        with (
            patch(
                "mutaties_cache_loader._read_sql_safe", side_effect=RuntimeError("boom")
            ),
            patch.object(cache, "_get_years_to_load", return_value={2026}),
        ):
            cache._refresh(db, "t1")  # must not raise

        assert cache._tenant_data["t1"] is seeded

    def test_refresh_raises_when_there_is_no_entry_to_keep(self, cache):
        db = MagicMock()
        db.get_cursor.return_value = _cursor_cm()

        with (
            patch(
                "mutaties_cache_loader._read_sql_safe", side_effect=RuntimeError("boom")
            ),
            patch.object(cache, "_get_years_to_load", return_value={2026}),
            pytest.raises(RuntimeError, match="boom"),
        ):
            cache._refresh(db, "t1")


class TestOnDemandLoading:
    def test_ensure_years_loaded_is_a_noop_without_an_entry(self, cache):
        cache._ensure_years_loaded(MagicMock(), "t1", [2024])
        assert cache._tenant_data == {}

    def test_ensure_years_loaded_skips_when_nothing_is_missing(self, cache):
        cache._tenant_data["t1"] = TenantCacheEntry(
            data=_frame([_row("Omzet", "3a", 1.0, jaar=2026)]),
            last_accessed=datetime.now(),
            last_loaded=datetime.now(),
            years_loaded={2026},
        )
        db = MagicMock()

        cache._ensure_years_loaded(db, "t1", [2026])

        db.get_cursor.assert_not_called()

    def test_ensure_years_loaded_appends_the_missing_year_without_replacing(
        self, cache
    ):
        cache._tenant_data["t1"] = TenantCacheEntry(
            data=_frame([_row("Omzet", "3a", 1.0, jaar=2026)]),
            last_accessed=datetime.now(),
            last_loaded=datetime.now(),
            years_loaded={2026},
        )
        db = MagicMock()
        db.get_cursor.return_value = _cursor_cm()
        new_rows = _frame([_row("Omzet", "3a", 2.0, jaar=2024)])
        new_rows["TransactionDate"] = "2024-06-30"

        with patch("mutaties_cache_loader._read_sql_safe", return_value=new_rows):
            cache._ensure_years_loaded(db, "t1", [2024])

        entry = cache._tenant_data["t1"]
        assert entry.years_loaded == {2026, 2024}
        # Append, not replace: the already-cached 2026 row must survive.
        assert sorted(entry.data["jaar"].unique()) == [2024, 2026]
        assert entry.data["Amount"].sum() == 3.0

    def test_load_additional_year_returns_false_when_already_cached(self, cache):
        cache._tenant_data["t1"] = TenantCacheEntry(
            data=_frame([_row("Omzet", "3a", 1.0, jaar=2026)]),
            last_accessed=datetime.now(),
            last_loaded=datetime.now(),
            years_loaded={2026},
        )

        assert cache.load_additional_year(MagicMock(), 2026, tenant="t1") is False

    def test_load_additional_year_distributes_rows_per_tenant_in_legacy_mode(
        self, cache
    ):
        db = MagicMock()
        db.get_cursor.return_value = _cursor_cm()
        rows = _frame(
            [
                _row("Omzet", "3a", 10.0, jaar=2025, admin="t1"),
                _row("Omzet", "3a", 20.0, jaar=2025, admin="t2"),
            ]
        )
        rows["TransactionDate"] = "2025-03-31"

        with patch("mutaties_cache_loader._read_sql_safe", return_value=rows):
            assert cache.load_additional_year(db, 2025) is True

        assert set(cache._tenant_data) == {"t1", "t2"}
        assert cache._tenant_data["t1"].data["Amount"].sum() == 10.0
        assert cache._tenant_data["t2"].years_loaded == {2025}

    def test_load_additional_year_reports_false_on_a_query_error(self, cache):
        db = MagicMock()
        db.get_cursor.return_value = _cursor_cm()

        with patch(
            "mutaties_cache_loader._read_sql_safe", side_effect=RuntimeError("boom")
        ):
            assert cache.load_additional_year(db, 2025) is False


# ============================================================================
# mutaties_cache_queries.py — the Aangifte-IB aggregation (the tax figures)
# ============================================================================


class TestAangifteIbAggregation:
    @staticmethod
    def _snapshot():
        return _frame(
            [
                # Balance-sheet rows (VW='N') cumulate across years up to the target.
                _row("Activa", "1", 100.0, vw="N", jaar=2024),
                _row("Activa", "1", 50.0, vw="N", jaar=2026),
                _row("Activa", "1", 25.0, vw="N", jaar=2027),  # future → excluded
                # P&L rows (VW='Y') count for the TARGET year only.
                _row("Omzet", "3a", 999.0, vw="Y", jaar=2024),
                _row("Omzet", "3a", 25.0, vw="Y", jaar=2026),
            ]
        )

    def test_balance_sheet_cumulates_while_pnl_is_target_year_only(self, cache):
        result = cache.query_aangifte_ib(2026, snapshot=self._snapshot())

        assert result == [
            {"Parent": "Activa", "Aangifte": "1", "Amount": 150.0},
            {"Parent": "Omzet", "Aangifte": "3a", "Amount": 25.0},
        ]

    def test_start_year_limits_the_balance_sheet_window(self, cache):
        result = cache.query_aangifte_ib(
            2026, snapshot=self._snapshot(), start_year=2026
        )

        # Only the 2026 balance-sheet row remains (50), and the P&L stays at 25.
        assert result == [
            {"Parent": "Activa", "Aangifte": "1", "Amount": 50.0},
            {"Parent": "Omzet", "Aangifte": "3a", "Amount": 25.0},
        ]

    def test_user_tenant_filter_runs_before_the_aggregation(self, cache):
        snapshot = _frame(
            [
                _row("Omzet", "3a", 100.0, jaar=2026, admin="t1"),
                _row("Omzet", "3a", 900.0, jaar=2026, admin="t2"),
            ]
        )

        result = cache.query_aangifte_ib(2026, snapshot=snapshot, user_tenants=["t1"])

        assert result == [{"Parent": "Omzet", "Aangifte": "3a", "Amount": 100.0}]

    def test_administration_filter_selects_one_administration(self, cache):
        snapshot = _frame(
            [
                _row("Omzet", "3a", 100.0, jaar=2026, admin="t1"),
                _row("Omzet", "3a", 900.0, jaar=2026, admin="t2"),
            ]
        )

        result = cache.query_aangifte_ib(2026, administration="t2", snapshot=snapshot)

        assert result == [{"Parent": "Omzet", "Aangifte": "3a", "Amount": 900.0}]

    def test_unloaded_cache_raises(self, cache):
        with pytest.raises(ValueError, match="Cache not loaded"):
            cache.query_aangifte_ib(2026)

    def test_tenant_lookup_marks_the_entry_as_accessed(self, cache):
        stale = datetime.now() - timedelta(hours=5)
        cache._tenant_data["t1"] = TenantCacheEntry(
            data=self._snapshot(),
            last_accessed=stale,
            last_loaded=stale,
            years_loaded={2024, 2026},
        )

        cache.query_aangifte_ib(2026, tenant="t1")

        assert cache._tenant_data["t1"].last_accessed > stale

    def test_details_group_by_account_and_respect_the_same_mask(self, cache):
        snapshot = _frame(
            [
                _row("Activa", "1", 30.0, vw="N", jaar=2026, rekn="0100"),
                _row("Activa", "1", 20.0, vw="N", jaar=2025, rekn="0100"),
                _row("Activa", "1", 5.0, vw="N", jaar=2026, rekn="0200"),
                _row("Activa", "2", 999.0, vw="N", jaar=2026, rekn="0100"),
                _row("Omzet", "3a", 999.0, vw="Y", jaar=2025, rekn="8000"),
            ]
        )

        details = cache.query_aangifte_ib_details(
            2026, "all", "Activa", "1", snapshot=snapshot
        )

        by_reknum = {row["Reknum"]: row["Amount"] for row in details}
        assert by_reknum == {"0100": 50.0, "0200": 5.0}


class TestAvailableLookups:
    def test_available_years_reads_the_database_first(self, cache):
        db = MagicMock()
        db.get_cursor.return_value = _cursor_cm()

        with patch(
            "mutaties_cache_queries.pd.read_sql",
            return_value=pd.DataFrame({"year": [2026, 2025, 2024]}),
        ):
            years = cache.get_available_years(db_manager=db, tenant="t1")

        assert years == ["2026", "2025", "2024"]

    def test_available_years_falls_back_to_the_cache_on_a_db_error(self, cache):
        db = MagicMock()
        db.get_cursor.side_effect = RuntimeError("db down")
        cache._tenant_data["t1"] = TenantCacheEntry(
            data=_frame([_row("Omzet", "3a", 1.0, jaar=2024)]),
            last_accessed=datetime.now(),
            last_loaded=datetime.now(),
            years_loaded={2024},
        )

        assert cache.get_available_years(db_manager=db, tenant="t1") == ["2024"]

    def test_available_years_requires_a_loaded_cache_without_a_db(self, cache):
        with pytest.raises(ValueError, match="Cache not loaded"):
            cache.get_available_years()

    def test_available_administrations_returns_only_the_scoped_tenant(self, cache):
        cache._tenant_data["t1"] = TenantCacheEntry(
            data=_frame([_row("Omzet", "3a", 1.0, jaar=2026, admin="t1")]),
            last_accessed=datetime.now(),
            last_loaded=datetime.now(),
            years_loaded={2026},
        )

        assert cache.get_available_administrations(tenant="t1") == ["t1"]

    def test_available_administrations_is_sorted_and_year_filtered(self, cache):
        cache._tenant_data["t1"] = TenantCacheEntry(
            data=_frame(
                [
                    _row("Omzet", "3a", 1.0, jaar=2026, admin="t2"),
                    _row("Omzet", "3a", 1.0, jaar=2026, admin="t1"),
                    _row("Omzet", "3a", 1.0, jaar=2025, admin="t3"),
                ]
            ),
            last_accessed=datetime.now(),
            last_loaded=datetime.now(),
            years_loaded={2025, 2026},
        )

        assert cache.get_available_administrations(year=2026) == ["t1", "t2"]
        assert cache.get_available_administrations() == ["t1", "t2", "t3"]
