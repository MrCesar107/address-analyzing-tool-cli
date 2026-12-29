# tests/scanners/test_hybrid_analysis.py
"""Test the HybridAnalysisScanner class."""

import pytest
import requests
from unittest.mock import MagicMock, patch
from src.scanners.hybrid_analysis import HybridAnalysisScanner
from src.core.exceptions import APIError, ConfigurationError, InvalidURLError


@pytest.fixture
def hybrid_analysis_scanner():
    """Fixture for a HybridAnalysisScanner instance."""
    return HybridAnalysisScanner(
        api_key="test_ha_key",
        base_url="https://hybrid-analysis.com/api/v2",
        timeout=15,
    )


def test_session_headers_configuration(hybrid_analysis_scanner):
    """Verify HybridAnalysis session sets required headers and does not set Content-Type globally."""
    headers = hybrid_analysis_scanner.session.headers
    assert headers["api-key"] == "test_ha_key"
    assert headers["User-Agent"] == "Falcon Sandbox"
    assert headers["Accept"] == "application/json"
    assert "Content-Type" not in headers


def test_scan_url_success(hybrid_analysis_scanner):
    """Test successful URL scanning with proper headers, payload, and timeout."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"id": "ha_scan_123", "finished": False}
    mock_response.raise_for_status.return_value = None

    with patch.object(hybrid_analysis_scanner.session, "post", return_value=mock_response) as mock_post:
        result = hybrid_analysis_scanner.scan_url("https://example.com/path")

    assert result["id"] == "ha_scan_123"
    mock_post.assert_called_once_with(
        "https://hybrid-analysis.com/api/v2/quick-scan/url",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={"url": "https://example.com/path", "scan_type": "all"},
        timeout=15,
    )


def test_scan_url_400_with_validation_errors(hybrid_analysis_scanner):
    """Test HTTP 400 with HybridAnalysis JSON message and validation_errors is extracted and surfaced."""
    mock_response = MagicMock()
    mock_response.status_code = 400
    mock_response.text = (
        '{"message": "Input data validation has failed.", '
        '"validation_errors": [{"field": "url", "errors": ["This value is not a valid URL."]}]}'
    )
    mock_response.json.return_value = {
        "message": "Input data validation has failed.",
        "validation_errors": [
            {"field": "url", "errors": ["This value is not a valid URL."]}
        ],
    }
    http_error = requests.exceptions.HTTPError(
        "400 Client Error: Bad Request for url: https://hybrid-analysis.com/api/v2/quick-scan/url",
        response=mock_response,
    )
    mock_response.raise_for_status.side_effect = http_error

    with patch.object(hybrid_analysis_scanner.session, "post", return_value=mock_response):
        with pytest.raises(APIError) as exc_info:
            hybrid_analysis_scanner.scan_url("https://example.com/bad")

    err = exc_info.value
    assert err.status_code == 400
    assert "https://example.com/bad" in str(err)
    assert "Input data validation has failed." in str(err)
    assert "url: This value is not a valid URL." in str(err)
    assert err.validation_errors == [
        {"field": "url", "errors": ["This value is not a valid URL."]}
    ]
    assert err.response_body == mock_response.text


def test_scan_url_400_plain_text_fallback(hybrid_analysis_scanner):
    """Test HTTP 400 with non-JSON response body falls back to raw response text."""
    mock_response = MagicMock()
    mock_response.status_code = 400
    mock_response.text = "Bad Request: malformed form parameter"
    mock_response.json.side_effect = ValueError("No JSON object could be decoded")
    http_error = requests.exceptions.HTTPError("400 Client Error", response=mock_response)
    mock_response.raise_for_status.side_effect = http_error

    with patch.object(hybrid_analysis_scanner.session, "post", return_value=mock_response):
        with pytest.raises(APIError) as exc_info:
            hybrid_analysis_scanner.scan_url("https://example.com")

    err = exc_info.value
    assert err.status_code == 400
    assert "Bad Request: malformed form parameter" in str(err)
    assert err.validation_errors is None


def test_scan_url_connection_error_without_response(hybrid_analysis_scanner):
    """Test RequestException with response=None is handled safely."""
    with patch.object(
        hybrid_analysis_scanner.session,
        "post",
        side_effect=requests.exceptions.ConnectionError("Connection refused"),
    ):
        with pytest.raises(APIError) as exc_info:
            hybrid_analysis_scanner.scan_url("https://example.com")

    assert exc_info.value.status_code is None
    assert "Connection refused" in str(exc_info.value)


def test_scan_url_timeout(hybrid_analysis_scanner):
    """Test timeout during URL scanning raises APIError."""
    with patch.object(
        hybrid_analysis_scanner.session,
        "post",
        side_effect=requests.exceptions.Timeout("Read timed out"),
    ):
        with pytest.raises(APIError) as exc_info:
            hybrid_analysis_scanner.scan_url("https://example.com")

    assert exc_info.value.status_code is None
    assert "timed out" in str(exc_info.value)
    assert "https://example.com" in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com",
        "ftp://example.com/file.zip",
        "https://127.0.0.1/admin",
        "https://192.168.1.10/login",
        "https://10.0.0.5",
        "not-a-url",
        "",
    ],
)
def test_scan_url_rejects_non_https_and_private_urls(hybrid_analysis_scanner, bad_url):
    """Test non-HTTPS schemes, private IPs, and invalid strings fail locally before calling the API."""
    with patch.object(hybrid_analysis_scanner.session, "post") as mock_post:
        with pytest.raises(InvalidURLError):
            hybrid_analysis_scanner.scan_url(bad_url)

    mock_post.assert_not_called()


def test_normalize_url_idn_unicode_and_ipv6():
    """Test _normalize_url encodes IDN hosts and non-ASCII paths without double-encoding %XX."""
    normalized = HybridAnalysisScanner._normalize_url(
        "HTTPS://münchen.de/café?name=josé&tag=a%20b"
    )
    assert normalized == "https://xn--mnchen-3ya.de/caf%C3%A9?name=jos%C3%A9&tag=a%20b"

    ipv6_url = HybridAnalysisScanner._normalize_url(
        "https://[2001:4860:4860::8888]:8443/path"
    )
    assert ipv6_url == "https://[2001:4860:4860::8888]:8443/path"


def test_retrieve_scan_results_success(hybrid_analysis_scanner):
    """Test successful scan retrieval passes timeout and returns JSON."""
    mock_response = MagicMock()
    mock_response.json.return_value = {"id": "ha_scan_123", "finished": True, "scanners_v2": {}}
    mock_response.raise_for_status.return_value = None

    with patch.object(hybrid_analysis_scanner.session, "get", return_value=mock_response) as mock_get:
        result = hybrid_analysis_scanner.retrieve_scan_results("ha_scan_123")

    assert result["finished"] is True
    mock_get.assert_called_once_with(
        "https://hybrid-analysis.com/api/v2/quick-scan/ha_scan_123",
        timeout=15,
    )


def test_retrieve_scan_results_400_error(hybrid_analysis_scanner):
    """Test HTTP 400 on retrieve_scan_results logs and surfaces API JSON message."""
    mock_response = MagicMock()
    mock_response.status_code = 400
    mock_response.text = '{"message": "Invalid quick scan ID"}'
    mock_response.json.return_value = {"message": "Invalid quick scan ID"}
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "400 Client Error", response=mock_response
    )

    with patch.object(hybrid_analysis_scanner.session, "get", return_value=mock_response):
        with pytest.raises(APIError) as exc_info:
            hybrid_analysis_scanner.retrieve_scan_results("bad_id")

    assert exc_info.value.status_code == 400
    assert "bad_id" in str(exc_info.value)
    assert "Invalid quick scan ID" in str(exc_info.value)


def test_retrieve_scan_results_timeout(hybrid_analysis_scanner):
    """Test timeout during retrieve_scan_results raises APIError."""
    with patch.object(
        hybrid_analysis_scanner.session,
        "get",
        side_effect=requests.exceptions.Timeout("Timed out"),
    ):
        with pytest.raises(APIError) as exc_info:
            hybrid_analysis_scanner.retrieve_scan_results("ha_scan_123")

    assert exc_info.value.status_code is None
    assert "timed out" in str(exc_info.value)


@pytest.mark.parametrize("empty_id", ["", "   ", None])
def test_retrieve_scan_results_empty_scan_id(hybrid_analysis_scanner, empty_id):
    """Test empty or None scan_id raises APIError without making an HTTP request."""
    with patch.object(hybrid_analysis_scanner.session, "get") as mock_get:
        with pytest.raises(APIError):
            hybrid_analysis_scanner.retrieve_scan_results(empty_id)

    mock_get.assert_not_called()


def test_missing_api_key_raises_configuration_error():
    """Test missing HybridAnalysis api_key omits header and raises ConfigurationError on call."""
    scanner = HybridAnalysisScanner(api_key=None, base_url="https://hybrid-analysis.com/api/v2")
    assert "api-key" not in scanner.session.headers

    with patch.object(scanner.session, "post") as mock_post, \
         patch.object(scanner.session, "get") as mock_get:
        with pytest.raises(ConfigurationError):
            scanner.scan_url("https://example.com")
        with pytest.raises(ConfigurationError):
            scanner.retrieve_scan_results("scan123")

    mock_post.assert_not_called()
    mock_get.assert_not_called()

