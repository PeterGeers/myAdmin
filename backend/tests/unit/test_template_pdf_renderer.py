"""Unit tests for ``TemplatePdfRenderer`` sample data + field-mapping generation.

code-quality-fixes-2026-12-01 task 9 named this service as untested. Two facets carry risk
without touching a database at all:

- the **placeholder invoice** a tenant sees in a template preview — its money fields must stay
  internally consistent (a preview whose nett ≠ gross − tax teaches the operator the wrong
  formula);
- ``generate_default_field_mappings`` — it infers currency/date/number formats from the
  placeholder NAME, so a wrong rule exports a formatted date as text (or a rounding mark on a
  non-money field).
"""

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from services.template_pdf_renderer import TemplatePdfRenderer


@pytest.fixture
def renderer():
    return TemplatePdfRenderer(MagicMock(), "Acme")


class TestPlaceholderStrData:
    def test_placeholder_money_fields_are_internally_consistent(self, renderer):
        data = renderer.get_placeholder_str_data()["data"]

        # nett = gross − tourist tax − channel fee, and net_amount = gross − tourist tax.
        assert data["amountNett"] == round(
            data["amountGross"] - data["amountTouristTax"] - data["amountChannelFee"],
            2,
        )
        assert data["net_amount"] == data["amountGross"] - data["amountTouristTax"]

    def test_placeholder_is_labelled_as_placeholder_data(self, renderer):
        result = renderer.get_placeholder_str_data()

        assert result["metadata"]["source"] == "placeholder"
        assert result["metadata"]["record_id"] == "PLACEHOLDER"

    def test_placeholder_carries_the_company_identity_fields(self, renderer):
        data = renderer.get_placeholder_str_data()["data"]

        assert data["company_name"]
        assert data["company_vat"]
        assert data["company_coc"]

    def test_placeholder_dates_are_real_dates_in_the_invoice_format(self, renderer):
        data = renderer.get_placeholder_str_data()["data"]

        assert datetime.strptime(data["invoice_date"], "%d-%m-%Y")
        assert data["invoice_number"].startswith("INV-")


class TestDefaultFieldMappings:
    @staticmethod
    def _mapping(renderer, template_type, content):
        return renderer.generate_default_field_mappings(template_type, content)

    def test_formats_are_inferred_from_the_placeholder_name(self, renderer):
        mapping = self._mapping(
            renderer,
            "str_invoice_nl",
            "{{ amountGross }} {{ checkinDate }} {{ nights }} {{ guestName }}",
        )

        fields = mapping["fields"]
        assert fields["amountGross"]["format"] == "currency"
        assert fields["amountGross"]["default"] == 0
        assert fields["checkinDate"]["format"] == "date"
        assert fields["nights"]["format"] == "number"
        assert fields["nights"]["default"] == 0
        assert fields["guestName"]["format"] == "text"
        assert fields["guestName"]["default"] == ""

    def test_currency_fields_carry_the_round_transform_only(self, renderer):
        currency = self._mapping(renderer, "str_invoice", "{{ vat_amount }}")["fields"]
        text = self._mapping(renderer, "str_invoice", "{{ guestName }}")["fields"]

        assert currency["vat_amount"]["transform"] == "round"
        assert "transform" not in text["guestName"]

    def test_static_company_fields_are_filled_and_marked_static(self, renderer):
        fields = self._mapping(
            renderer, "str_invoice_nl", "{{ company_name }} {{ company_vat }}"
        )["fields"]

        assert fields["company_name"]["source"] == "static"
        assert fields["company_name"]["default"]
        assert fields["company_vat"]["default"]

    def test_table_rows_is_a_calculation_not_a_database_field(self, renderer):
        fields = self._mapping(renderer, "str_invoice", "{{ table_rows }}")["fields"]

        assert fields["table_rows"]["source"] == "calculation"
        assert fields["table_rows"]["default"] == ""

    @pytest.mark.parametrize(
        "template_type,locale",
        [("str_invoice_nl", "nl_NL"), ("str_invoice_en", "en_US")],
    )
    def test_locale_follows_the_template_type(self, renderer, template_type, locale):
        mapping = self._mapping(renderer, template_type, "{{ guestName }}")

        assert mapping["formatting"]["locale"] == locale
        assert mapping["formatting"]["currency"] == "EUR"
        assert mapping["formatting"]["number_decimals"] == 2

    def test_str_invoice_gets_the_vat_and_tourist_tax_conditionals(self, renderer):
        mapping = self._mapping(renderer, "str_invoice_nl", "{{ guestName }}")

        conditionals = mapping["conditionals"]
        assert [c["field"] for c in conditionals] == ["vat_amount", "tourist_tax"]
        assert all(c["action"] == "show" for c in conditionals)
        assert all(c["operator"] == "gt" for c in conditionals)

    def test_other_template_types_have_no_conditionals(self, renderer):
        mapping = self._mapping(renderer, "btw_aangifte", "{{ guestName }}")

        assert mapping["conditionals"] == []

    def test_a_broken_template_content_returns_the_minimal_fallback(self, renderer):
        # The generator is defensive: unparseable content must not take the preview down.
        mapping = renderer.generate_default_field_mappings("str_invoice", None)

        assert mapping["fields"] == {}
        assert mapping["formatting"]["locale"] == "nl_NL"
