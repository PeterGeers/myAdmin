"""
Unit tests for GoogleDriveService.list_subfolders() error contract.

Covers the additive ``raise_on_error`` keyword added so that ``GET /api/folders``
can distinguish "the Facturen folder is empty" (200 []) from "the listing
failed" (502). The default keeps the historical []-on-error behaviour for the
other callers.

The legacy ``test_google_drive.py`` module is not ruff-formatted, so new cases
live here to keep the formatting gate (pre-commit hook) green without a
whole-file reformat.
"""

from unittest.mock import Mock, patch

import pytest

from google_drive_service import GoogleDriveService


def _drive_with_failing_list():
    """Build a GoogleDriveService whose files().list().execute() raises."""
    mock_service = Mock()
    mock_files = Mock()
    mock_list = Mock()
    mock_list.return_value.execute.side_effect = Exception("API Error")
    mock_files.return_value.list = mock_list
    mock_service.files = mock_files
    return mock_service


class TestListSubfoldersErrorContract:
    @patch("google_drive_service.GoogleDriveService._authenticate")
    def test_list_subfolders_default_returns_empty_list_on_error(
        self, mock_authenticate
    ):
        """Without raise_on_error a Drive failure stays an empty list."""
        mock_authenticate.return_value = _drive_with_failing_list()

        drive = GoogleDriveService("GoodwinSolutions")

        assert drive.list_subfolders() == []

    @patch("google_drive_service.GoogleDriveService._authenticate")
    def test_list_subfolders_raise_on_error_propagates(self, mock_authenticate):
        """With raise_on_error=True the API failure reaches the caller."""
        mock_authenticate.return_value = _drive_with_failing_list()

        drive = GoogleDriveService("GoodwinSolutions")

        with pytest.raises(Exception, match="API Error"):
            drive.list_subfolders(raise_on_error=True)
