"""Unit tests for ``TripCalculationService`` (zzp trip summaries + bijtelling).

code-quality-fixes-2026-12-01 task 9 named this service as untested. It is money code:
``tax_deduction = zakelijk_km × default_km_rate`` (the ZZP tax deduction), the bijtelling
thresholds that decide whether a company-car driver must report private use, and the
miles→km conversion applied before any of that arithmetic. Rounding here changes a user's
tax figure, so every branch is asserted against a concrete expected amount.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services.zzp_trip_calculation_service import MILES_TO_KM, TripCalculationService


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def param_service():
    service = MagicMock()
    # Default: no tenant parameter → the service falls back to MODULE_REGISTRY defaults.
    service.get_param.return_value = None
    return service


@pytest.fixture
def svc(db, param_service):
    return TripCalculationService(
        SimpleNamespace(db=db, parameter_service=param_service)
    )


def _vehicle(vehicle_type="private_for_business", unit="km"):
    return {"id": 1, "vehicle_type": vehicle_type, "odometer_unit": unit}


def _categories(zakelijk=0, prive=0, woonwerk=0):
    rows = []
    if zakelijk:
        rows.append({"trip_category": "Zakelijk", "total_km": zakelijk})
    if prive:
        rows.append({"trip_category": "Privé", "total_km": prive})
    if woonwerk:
        rows.append({"trip_category": "Woon-werk", "total_km": woonwerk})
    return rows


class TestTaxDeduction:
    def test_deduction_is_zakelijk_km_times_the_default_rate_in_cents(self, svc, db):
        db.execute_query.side_effect = [
            [_vehicle()],
            _categories(zakelijk=100, prive=10, woonwerk=5),
            [],
        ]

        summary = svc.get_summary("t1", 1, 2026)

        # 100 km × €0,23 = €23,00 — the ZZP deduction.
        assert summary["tax_deduction"] == 23.0
        assert summary["zakelijk_km"] == 100
        assert summary["prive_km"] == 10
        assert summary["woonwerk_km"] == 5
        assert summary["total_km"] == 115
        assert summary["bijtelling_km"] == 15

    def test_rate_comes_from_the_tenant_parameter_when_set(
        self, svc, db, param_service
    ):
        param_service.get_param.side_effect = lambda ns, key, tenant=None: (
            0.19 if key == "default_km_rate" else None
        )
        db.execute_query.side_effect = [
            [_vehicle()],
            _categories(zakelijk=200),
            [],
        ]

        summary = svc.get_summary("t1", 1, 2026)

        assert summary["tax_deduction"] == 38.0  # 200 × 0,19

    def test_deduction_rounds_to_cents_not_to_whole_euros(self, svc, db, param_service):
        param_service.get_param.side_effect = lambda ns, key, tenant=None: (
            0.23 if key == "default_km_rate" else None
        )
        db.execute_query.side_effect = [
            [_vehicle()],
            _categories(zakelijk=101),
            [],
        ]

        # 101 × 0,23 = 23,23 — a 2-decimal figure the driver can put on the return.
        assert svc.get_summary("t1", 1, 2026)["tax_deduction"] == 23.23

    def test_a_business_vehicle_gets_no_kilometre_deduction(self, svc, db):
        db.execute_query.side_effect = [
            [_vehicle(vehicle_type="business")],
            _categories(zakelijk=500, prive=600),
            [],
        ]

        summary = svc.get_summary("t1", 1, 2026)

        assert summary["tax_deduction"] == 0.0

    def test_unknown_vehicle_raises_before_any_arithmetic(self, svc, db):
        db.execute_query.return_value = []

        with pytest.raises(ValueError, match="Vehicle 9 not found"):
            svc.get_summary("t1", 9, 2026)


class TestMilesConversion:
    def test_miles_are_converted_before_the_money_math(self, svc, db, param_service):
        param_service.get_param.side_effect = lambda ns, key, tenant=None: (
            0.23 if key == "default_km_rate" else None
        )
        db.execute_query.side_effect = [
            [_vehicle(unit="miles")],
            _categories(zakelijk=100),
            [],
        ]

        summary = svc.get_summary("t1", 1, 2026)

        km = round(100 * MILES_TO_KM)  # 161
        assert summary["zakelijk_km"] == km
        assert summary["tax_deduction"] == round(km * 0.23, 2)  # 37.03

    def test_total_km_is_converted_from_the_raw_sum(self, svc, db):
        # Pinned behaviour: total_km converts the RAW sum while each category is rounded
        # separately — the part-km can therefore sum to 6 while total_km is 5. total_km is
        # the figure the UI shows, so the rounding rule is asserted rather than assumed.
        db.execute_query.side_effect = [
            [_vehicle(unit="miles")],
            _categories(zakelijk=1, prive=1, woonwerk=1),
            [],
        ]

        summary = svc.get_summary("t1", 1, 2026)

        assert summary["total_km"] == round(3 * MILES_TO_KM)  # 5
        assert (
            summary["zakelijk_km"] + summary["prive_km"] + summary["woonwerk_km"]
            == round(1 * MILES_TO_KM) * 3  # 6
        )


class TestBijtellingThresholds:
    def test_warning_fires_at_the_default_400_km_threshold(self, svc, db):
        db.execute_query.side_effect = [
            [_vehicle(vehicle_type="business")],
            _categories(zakelijk=100, prive=400),
            [],
        ]

        summary = svc.get_summary("t1", 1, 2026)

        assert summary["bijtelling_km"] == 400
        assert summary["bijtelling_warning"] is True
        assert summary["bijtelling_limit"] == 500

    def test_399_km_stays_below_the_default_warning_threshold(self, svc, db):
        db.execute_query.side_effect = [
            [_vehicle(vehicle_type="business")],
            _categories(prive=399),
            [],
        ]

        assert svc.get_summary("t1", 1, 2026)["bijtelling_warning"] is False

    def test_thresholds_honour_tenant_overrides(self, svc, db, param_service):
        param_service.get_param.side_effect = lambda ns, key, tenant=None: {
            "bijtelling_limit": 250,
            "bijtelling_warning_threshold": 100,
        }.get(key)
        db.execute_query.side_effect = [
            [_vehicle(vehicle_type="business")],
            _categories(prive=150),
            [],
        ]

        summary = svc.get_summary("t1", 1, 2026)

        assert summary["bijtelling_limit"] == 250
        assert summary["bijtelling_warning"] is True

    def test_status_reports_remaining_km_and_exceeded_flag(self, svc, db):
        db.execute_query.side_effect = [
            [_vehicle(vehicle_type="business")],
            [{"total_km": 501}],
        ]

        status = svc.get_bijtelling_status("t1", 1, 2026)

        assert status["bijtelling_km"] == 501
        assert status["bijtelling_exceeded"] is True
        assert status["remaining_km"] == 0
        assert status["bijtelling_warning"] is True

    def test_status_never_reports_a_negative_remaining_amount(self, svc, db):
        db.execute_query.side_effect = [
            [_vehicle(vehicle_type="business")],
            [{"total_km": 300}],
        ]

        status = svc.get_bijtelling_status("t1", 1, 2026)

        assert status["remaining_km"] == 200
        assert status["bijtelling_exceeded"] is False

    def test_status_converts_miles_before_the_threshold_check(self, svc, db):
        db.execute_query.side_effect = [
            [_vehicle(vehicle_type="business", unit="miles")],
            [{"total_km": 100}],
        ]

        status = svc.get_bijtelling_status("t1", 1, 2026)

        assert status["bijtelling_km"] == round(100 * MILES_TO_KM)  # 161
        assert status["remaining_km"] == 500 - 161

    def test_status_absent_vehicle_raises(self, svc, db):
        db.execute_query.return_value = []

        with pytest.raises(ValueError, match="Vehicle 9 not found"):
            svc.get_bijtelling_status("t1", 9, 2026)


class TestParameterFallback:
    def test_categories_fall_back_to_the_module_registry(self, svc, param_service):
        categories = svc.get_trip_categories("t1")

        assert isinstance(categories, list) and categories
        param_service.get_param.assert_called_once_with(
            "zzp_ritten", "trip_categories", tenant="t1"
        )

    def test_purposes_fall_back_to_the_module_registry(self, svc):
        purposes = svc.get_trip_purposes("t1")

        assert isinstance(purposes, list) and purposes

    def test_tenant_values_win_over_the_registry(self, svc, param_service):
        param_service.get_param.side_effect = lambda ns, key, tenant=None: (
            ["Eigen categorie"] if key == "trip_categories" else None
        )

        assert svc.get_trip_categories("t1") == ["Eigen categorie"]

    def test_a_parent_without_a_parameter_service_uses_the_registry(self, db):
        svc = TripCalculationService(SimpleNamespace(db=db, parameter_service=None))

        assert svc.get_trip_categories("t1")
        assert svc.get_trip_purposes("t1")
