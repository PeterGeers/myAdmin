"""Unit tests for the XLSX export helpers (styles / download / progress export).

code-quality-fixes-2026-12-01 task 9 named ``xlsx_report_generators``,
``xlsx_styles`` and ``xlsx_download_helpers`` as untested. The financial exports are what a
tenant hands to an accountant, so the assertions here are about the file that comes out:

- the ``Amount`` column is the only one carrying the money number format (a mis-detected
  column silently exports raw floats);
- every download outcome is counted and the failures are written to ``download_log.txt`` —
  the operator's only trail for a missing invoice PDF;
- an S3 key is never confused with a Google-Drive URL (each goes to a different provider).
"""

from unittest.mock import MagicMock, patch

import pytest
from openpyxl import Workbook

from xlsx_report_generators import XLSXProgressExportMixin
from xlsx_styles import (
    AMOUNT_NUMBER_FORMAT,
    apply_header_style,
    apply_worksheet_formatting,
    format_amount_column,
)


class _Processor(XLSXProgressExportMixin):
    """The real mixin chain over a tiny host that provides the processor seams."""

    def __init__(self, base_path):
        self.default_output_base_path = str(base_path)
        self.folder_search_log = []

    def _get_output_base_path(self, administration):  # host method the mixin expects
        return self.default_output_base_path


@pytest.fixture
def processor(tmp_path):
    return _Processor(tmp_path)


def _sheet(headers, rows):
    book = Workbook()
    sheet = book.active
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    return sheet


# ============================================================================
# xlsx_styles.py — what gets the money number format
# ============================================================================


class TestXlsxStyles:
    def test_header_row_is_bold_and_bordered(self):
        sheet = _sheet(["ReferenceNumber", "Amount"], [["REF-1", 10.0]])

        apply_header_style(sheet)

        for cell in sheet[1]:
            assert cell.font.bold is True
            assert cell.border.left.style == "thin"
            assert cell.border.bottom.style == "thin"

    def test_only_the_amount_column_receives_the_money_format(self):
        sheet = _sheet(
            ["ReferenceNumber", "Amount"],
            [["REF-1", 1234.5], ["REF-2", None]],
        )

        format_amount_column(sheet)

        assert sheet["B2"].number_format == AMOUNT_NUMBER_FORMAT
        # A blank amount keeps the default format (nothing to format).
        assert sheet["B3"].number_format == "General"
        # The identifier column must NOT be reformatted as money.
        assert sheet["A2"].number_format == "General"

    def test_a_sheet_without_an_amount_header_is_left_alone(self):
        sheet = _sheet(["Reknum", "AccountName"], [["8000", "Omzet"]])

        format_amount_column(sheet)

        assert sheet["A2"].number_format == "General"
        assert sheet["B2"].number_format == "General"

    def test_full_formatting_applies_styles_and_the_autofilter(self):
        sheet = _sheet(["ReferenceNumber", "Amount"], [["REF-1", 1.0]])

        apply_worksheet_formatting(sheet)

        assert sheet["A1"].font.bold is True
        assert sheet["B2"].number_format == AMOUNT_NUMBER_FORMAT
        assert sheet.auto_filter.ref == sheet.dimensions


# ============================================================================
# xlsx_download_helpers.py — provider routing, the download log, S3 writes
# ============================================================================


class TestIsS3Key:
    @pytest.mark.parametrize(
        "doc_url,expected",
        [
            (None, False),
            ("", False),
            (123, False),
            ("Acme/invoices/Supplier/uuid_file.pdf", True),
            ("https://drive.google.com/file/d/abc/view", False),
            ("plainname.pdf", False),
        ],
    )
    def test_s3_keys_and_drive_urls_are_never_confused(
        self, processor, doc_url, expected
    ):
        assert processor._is_s3_key(doc_url) is expected


class TestDownloadLog:
    def test_log_records_failures_and_folder_searches(self, processor, tmp_path):
        processor.folder_search_log = [
            {
                "document_searched": "invoice.pdf",
                "folder_id": "FOLDER-1",
                "files_found": ["a.pdf", "b.pdf"],
            }
        ]
        failed = [
            {
                "ReferenceNumber": "REF-9",
                "Document": "invoice.pdf",
                "DocUrl": "Acme/invoices/invoice.pdf",
            }
        ]

        processor._write_download_log(str(tmp_path), "Acme", 2026, failed)

        text = (tmp_path / "download_log.txt").read_text(encoding="utf-8")
        assert "Download Log - Acme 2026" in text
        assert "FAILED DOWNLOADS:" in text
        assert "Reference Number: REF-9" in text
        assert "URL: Acme/invoices/invoice.pdf" in text
        assert "FOLDER SEARCH RESULTS:" in text
        assert "Searched for: invoice.pdf" in text
        assert "Files found: a.pdf, b.pdf" in text

    def test_log_omits_the_failure_section_when_everything_downloaded(
        self, processor, tmp_path
    ):
        processor._write_download_log(str(tmp_path), "Acme", 2026, [])

        text = (tmp_path / "download_log.txt").read_text(encoding="utf-8")
        assert "FAILED DOWNLOADS:" not in text
        assert "FOLDER SEARCH RESULTS:" not in text


class TestS3Download:
    def test_s3_download_writes_the_object_bytes(self, processor, tmp_path):
        storage = MagicMock()
        storage.download.return_value = b"pdf-bytes"

        with patch(
            "xlsx_download_helpers.get_s3_storage", return_value=storage
        ) as resolver:
            assert (
                processor._download_s3_file(
                    "Acme/invoices/ref/invoice.pdf", str(tmp_path), "Acme"
                )
                is True
            )

        resolver.assert_called_once_with("Acme")
        storage.download.assert_called_once_with("Acme/invoices/ref/invoice.pdf")
        assert (tmp_path / "invoice.pdf").read_bytes() == b"pdf-bytes"

    def test_s3_download_failure_returns_false_and_writes_nothing(
        self, processor, tmp_path
    ):
        storage = MagicMock()
        storage.download.side_effect = RuntimeError("NoSuchKey")

        with patch("xlsx_download_helpers.get_s3_storage", return_value=storage):
            assert (
                processor._download_s3_file("Acme/x.pdf", str(tmp_path), "Acme")
                is False
            )

        assert list(tmp_path.iterdir()) == []


class TestDriveDownload:
    @pytest.mark.parametrize(
        "doc_url,expected_id",
        [
            ("https://drive.google.com/file/d/FILE-1/view?usp=sharing", "FILE-1"),
            ("https://drive.google.com/drive/folders/FOLDER-1", "FOLDER-1"),
            ("https://example.test/download?id=FILE-2", "FILE-2"),
            ("https://example.test/raw/FILE-3", "FILE-3"),
        ],
    )
    def test_file_id_is_extracted_from_every_url_shape(
        self, processor, tmp_path, doc_url, expected_id
    ):
        service = MagicMock()
        service.files.return_value.get.return_value.execute.return_value = {
            "name": "invoice.pdf",
            "mimeType": "application/pdf",
        }

        with patch("xlsx_download_helpers.MediaIoBaseDownload") as downloader:
            downloader.return_value.next_chunk.return_value = (None, True)
            assert (
                processor._download_drive_file(service, doc_url, str(tmp_path)) is True
            )

        service.files.return_value.get_media.assert_called_once_with(fileId=expected_id)
        assert (tmp_path / "invoice.pdf").exists()

    def test_a_folder_url_delegates_to_the_folder_search(self, processor, tmp_path):
        service = MagicMock()
        service.files.return_value.get.return_value.execute.return_value = {
            "name": "Invoices",
            "mimeType": "application/vnd.google-apps.folder",
        }

        with patch.object(
            processor, "_find_document_in_folder", return_value=True
        ) as finder:
            ok = processor._download_drive_file(
                service,
                "https://drive.google.com/drive/folders/FOLDER-1",
                str(tmp_path),
                "invoice.pdf",
            )

        assert ok is True
        finder.assert_called_once_with(
            service, "FOLDER-1", str(tmp_path), "invoice.pdf"
        )

    def test_folder_search_logs_the_miss_and_returns_false(self, processor):
        service = MagicMock()
        service.files.return_value.list.return_value.execute.return_value = {
            "files": [
                {"id": "1", "name": "other.pdf", "mimeType": "application/pdf"},
                {
                    "id": "2",
                    "name": "sub",
                    "mimeType": "application/vnd.google-apps.folder",
                },
            ]
        }

        assert (
            processor._find_document_in_folder(service, "F", "/tmp", "invoice.pdf")
            is False
        )
        assert processor.folder_search_log == [
            {
                "document_searched": "invoice.pdf",
                "folder_id": "F",
                "files_found": ["other.pdf"],
            }
        ]

    def test_drive_service_is_skipped_for_the_s3_provider(self, processor):
        with patch(
            "xlsx_download_helpers.resolve_storage_provider",
            return_value="s3_shared",
        ):
            assert processor._get_drive_service("Acme") is None

    def test_drive_service_is_returned_for_the_drive_provider(self, processor):
        with (
            patch(
                "xlsx_download_helpers.resolve_storage_provider",
                return_value="google_drive",
            ),
            patch("xlsx_download_helpers.GoogleDriveService") as drive_class,
        ):
            drive_class.return_value.service = "drive-client"
            assert processor._get_drive_service("Acme") == "drive-client"


# ============================================================================
# xlsx_report_generators.py — the export outcome counts and the log trail
# ============================================================================


class TestExportFiles:
    def test_missing_doc_url_column_exports_nothing(self, processor):
        assert processor.export_files([{"ReferenceNumber": "REF-1"}], 2026, "Acme") == 0

    def test_no_downloadable_documents_exports_nothing(self, processor):
        data = [
            {"ReferenceNumber": "REF-1", "Document": "a.pdf", "DocUrl": ""},
            {"ReferenceNumber": "REF-2", "Document": "b.pdf", "DocUrl": None},
        ]

        assert processor.export_files(data, 2026, "Acme") == 0

    def test_only_successful_s3_downloads_are_counted_and_failures_are_logged(
        self, processor, tmp_path
    ):
        data = [
            {
                "ReferenceNumber": "REF-1",
                "Document": "one.pdf",
                "DocUrl": "Acme/invoices/REF-1/one.pdf",
            },
            {
                "ReferenceNumber": "REF-2",
                "Document": "two.pdf",
                "DocUrl": "Acme/invoices/REF-2/two.pdf",
            },
        ]

        with patch.object(
            processor, "_download_s3_file", side_effect=[True, False]
        ) as download:
            exported = processor.export_files(data, 2026, "Acme")

        assert exported == 1
        assert download.call_count == 2
        # The failed reference must be traceable from the exported folder.
        log = (tmp_path / "Acme2026" / "download_log.txt").read_text(encoding="utf-8")
        assert "Reference Number: REF-2" in log
        assert "Reference Number: REF-1" not in log

    def test_drive_urls_use_the_drive_downloader_not_the_s3_one(
        self, processor, tmp_path
    ):
        data = [
            {
                "ReferenceNumber": "REF-3",
                "Document": "three.pdf",
                "DocUrl": "https://drive.google.com/file/d/FILE-3/view",
            }
        ]

        with (
            patch.object(processor, "_get_drive_service", return_value="drive"),
            patch.object(
                processor, "_download_drive_file", return_value=True
            ) as drive_download,
            patch.object(processor, "_download_s3_file") as s3_download,
        ):
            exported = processor.export_files(data, 2026, "Acme")

        assert exported == 1
        drive_download.assert_called_once()
        s3_download.assert_not_called()
