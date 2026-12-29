# tests/scanners/test_base_scanner_concrete.py
"""Test the BaseScanner class using a function-based approach."""

import pytest
from unittest.mock import MagicMock
from src.scanners.base_scanner import BaseScanner
from src.core.exceptions import InvalidURLError


@pytest.fixture
def test_scanner():
    """Fixture to provide a concrete TestScanner instance."""
    class TestScanner(BaseScanner):
        def scan_url(self, url: str) -> dict:
            return {"status": "success"}

        def retrieve_scan_results(self, scan_id: str) -> dict:
            return {"status": "success", "id": scan_id}

    scanner = TestScanner(api_key="test", base_url="https://sandbox.recordedfuture.com")
    return scanner

def test_base_scanner_initialization(test_scanner):
    """Test that BaseScanner initializes correctly with retry logic including 429."""
    adapter = test_scanner.session.get_adapter("https://")
    assert adapter.max_retries.total == 3
    assert adapter.max_retries.backoff_factor == 1
    assert 429 in adapter.max_retries.status_forcelist
    assert adapter.max_retries.respect_retry_after_header is True

def test_validate_url_valid(test_scanner):
    """Test URL validation for valid URLs."""
    test_scanner.base_url = "http://example.com"
    test_scanner.validate_url("https://www.example.com")  # Should not raise an exception

def test_validate_url_invalid(test_scanner):
    """Test URL validation for invalid URLs."""
    test_scanner.base_url = "http://example.com"
    with pytest.raises(InvalidURLError):
        test_scanner.validate_url("not-a-url")


@pytest.mark.parametrize(
    "rejected_url",
    [
        "http://www.example.com",
        "ftp://example.com/resource",
        "https://127.0.0.1",
        "https://192.168.1.1",
        "https://10.0.0.1",
        "",
    ],
)
def test_validate_url_rejects_non_https_and_private_ips(test_scanner, rejected_url):
    """Test URL validation enforces HTTPS-only and rejects private/loopback IPs."""
    with pytest.raises(InvalidURLError):
        test_scanner.validate_url(rejected_url)


def test_base_scanner_normalize_url():
    """Test shared _normalize_url handles IDN, UTF-8, %XX preservation, and IPv6."""
    assert (
        BaseScanner._normalize_url("HTTPS://münchen.de/café?q=a%20b")
        == "https://xn--mnchen-3ya.de/caf%C3%A9?q=a%20b"
    )
    assert (
        BaseScanner._normalize_url("https://[2001:4860:4860::8888]:8443/path")
        == "https://[2001:4860:4860::8888]:8443/path"
    )


def test_extract_error_details_triage_format():
    """Test _extract_error_details formats Triage {'error', 'message'} JSON bodies."""
    mock_response = MagicMock()
    mock_response.status_code = 400
    mock_response.text = '{"error": "INVALID_REQUEST", "message": "Missing kind"}'
    mock_response.json.return_value = {
        "error": "INVALID_REQUEST",
        "message": "Missing kind",
    }

    status_code, detail, val_errors, raw_body = BaseScanner._extract_error_details(mock_response)
    assert status_code == 400
    assert detail == "INVALID_REQUEST: Missing kind"
    assert val_errors is None
    assert raw_body == mock_response.text

