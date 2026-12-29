# tests/scanners/test_recorded_future.py
"""Test the RecordedFutureScanner class."""

import pytest
import requests
from unittest.mock import patch, MagicMock
from src.scanners.recorded_future import RecordedFutureScanner
from src.core.exceptions import APIError, ConfigurationError, InvalidURLError


def test_session_headers_configuration(recorded_future_scanner):
    """Verify RecordedFuture session sets Authorization/Accept and does not set Content-Type globally."""
    headers = recorded_future_scanner.session.headers
    assert headers["Authorization"] == "Bearer test_api_key_123"
    assert headers["Accept"] == "application/json"
    assert "Content-Type" not in headers


def test_missing_api_key_does_not_set_bearer_none(base_url):
    """Verify None/empty api_key omits Authorization header and fails fast on scan/retrieve."""
    scanner = RecordedFutureScanner(api_key=None, base_url=base_url)
    assert "Authorization" not in scanner.session.headers

    with patch.object(scanner.session, "post") as mock_post, \
         patch.object(scanner.session, "get") as mock_get:
        with pytest.raises(ConfigurationError):
            scanner.scan_url("https://example.com")
        with pytest.raises(ConfigurationError):
            scanner.retrieve_scan_results("scan123")

    mock_post.assert_not_called()
    mock_get.assert_not_called()


def test_scan_url_success(recorded_future_scanner, mock_recorded_future_api):
    """Test successful URL scanning submits kind='url' JSON payload and timeout."""
    post_mock, _ = mock_recorded_future_api

    mock_response = MagicMock()
    mock_response.json.return_value = {"id": "scan123", "status": "pending"}
    mock_response.raise_for_status.return_value = None
    post_mock.return_value = mock_response

    result = recorded_future_scanner.scan_url("https://example.com/test")
    assert result["id"] == "scan123"
    post_mock.assert_called_once_with(
        "https://sandbox.recordedfuture.com/api/v0/samples",
        json={"kind": "url", "url": "https://example.com/test"},
        timeout=30,
    )


def test_scan_url_normalizes_idn_and_unicode(recorded_future_scanner, mock_recorded_future_api):
    """Test URL whitespace stripping and IDN/UTF-8 normalization before POST /samples."""
    post_mock, _ = mock_recorded_future_api

    mock_response = MagicMock()
    mock_response.json.return_value = {"id": "scan_unicode", "status": "pending"}
    mock_response.raise_for_status.return_value = None
    post_mock.return_value = mock_response

    recorded_future_scanner.scan_url("  HTTPS://münchen.de/café?q=a%20b  ")
    post_mock.assert_called_once_with(
        "https://sandbox.recordedfuture.com/api/v0/samples",
        json={"kind": "url", "url": "https://xn--mnchen-3ya.de/caf%C3%A9?q=a%20b"},
        timeout=30,
    )


def test_scan_url_timeout(recorded_future_scanner):
    """Test timeout during URL scanning."""
    with patch("requests.Session.post") as mock_post:
        mock_post.side_effect = requests.exceptions.Timeout("Request timed out")

        with pytest.raises(APIError) as exc_info:
            recorded_future_scanner.scan_url("https://example.com")

        assert exc_info.value.status_code is None
        assert "timed out" in str(exc_info.value)
        assert "https://example.com" in str(exc_info.value)


def test_scan_url_http_error(recorded_future_scanner, mock_recorded_future_api):
    """Test HTTP error with Triage JSON error body is extracted and surfaced."""
    post_mock, _ = mock_recorded_future_api

    mock_response = MagicMock()
    mock_response.status_code = 400
    mock_response.text = '{"error": "BAD_REQUEST", "message": "Invalid URL target"}'
    mock_response.json.return_value = {
        "error": "BAD_REQUEST",
        "message": "Invalid URL target",
    }
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "400 Client Error", response=mock_response
    )
    post_mock.return_value = mock_response

    with pytest.raises(APIError) as exc_info:
        recorded_future_scanner.scan_url("https://example.com")

    err = exc_info.value
    assert err.status_code == 400
    assert "BAD_REQUEST: Invalid URL target" in str(err)
    assert "https://example.com" in str(err)
    assert err.response_body == mock_response.text


def test_scan_url_http_error_plain_text_fallback(recorded_future_scanner, mock_recorded_future_api):
    """Test non-JSON HTTP error falls back to raw response text."""
    post_mock, _ = mock_recorded_future_api

    mock_response = MagicMock()
    mock_response.status_code = 500
    mock_response.text = "Internal gateway error"
    mock_response.json.side_effect = ValueError("Not JSON")
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "500 Server Error", response=mock_response
    )
    post_mock.return_value = mock_response

    with pytest.raises(APIError) as exc_info:
        recorded_future_scanner.scan_url("https://example.com")

    assert exc_info.value.status_code == 500
    assert "Internal gateway error" in str(exc_info.value)


def test_scan_url_connection_error_without_response(recorded_future_scanner):
    """Test RequestException with response=None is handled safely."""
    with patch("requests.Session.post") as mock_post:
        mock_post.side_effect = requests.exceptions.ConnectionError("DNS lookup failed")

        with pytest.raises(APIError) as exc_info:
            recorded_future_scanner.scan_url("https://example.com")

    assert exc_info.value.status_code is None
    assert "DNS lookup failed" in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com",
        "ftp://example.com/file",
        "https://127.0.0.1",
        "https://192.168.1.5",
        "not-a-url",
        "",
    ],
)
def test_scan_url_rejects_invalid_and_non_https_urls(recorded_future_scanner, bad_url):
    """Test non-HTTPS and private/invalid URLs raise InvalidURLError before calling API."""
    with patch.object(recorded_future_scanner.session, "post") as mock_post:
        with pytest.raises(InvalidURLError):
            recorded_future_scanner.scan_url(bad_url)

    mock_post.assert_not_called()


def test_retrieve_scan_results_success(recorded_future_scanner, mock_recorded_future_api):
    """Test successful retrieval of scan results passes timeout and returns JSON."""
    _, get_mock = mock_recorded_future_api

    mock_response = MagicMock()
    mock_response.json.return_value = {"status": "reported", "completed": "2026-01-01T00:00:00Z", "tasks": {}}
    mock_response.raise_for_status.return_value = None
    get_mock.return_value = mock_response

    result = recorded_future_scanner.retrieve_scan_results("scan123")
    assert result["status"] == "reported"
    get_mock.assert_called_once_with(
        "https://sandbox.recordedfuture.com/api/v0/samples/scan123/summary",
        timeout=30,
    )


def test_retrieve_scan_results_timeout(recorded_future_scanner):
    """Test timeout during scan result retrieval."""
    with patch("requests.Session.get") as mock_get:
        mock_get.side_effect = requests.exceptions.Timeout("Request timed out")

        with pytest.raises(APIError) as exc_info:
            recorded_future_scanner.retrieve_scan_results("scan123")

        assert exc_info.value.status_code is None
        assert "timed out" in str(exc_info.value)
        assert "scan123" in str(exc_info.value)


def test_retrieve_scan_results_http_error(recorded_future_scanner, mock_recorded_future_api):
    """Test HTTP 404 with Triage JSON error body is extracted and surfaced."""
    _, get_mock = mock_recorded_future_api

    mock_response = MagicMock()
    mock_response.status_code = 404
    mock_response.text = '{"error": "NOT_FOUND", "message": "Sample not found"}'
    mock_response.json.return_value = {
        "error": "NOT_FOUND",
        "message": "Sample not found",
    }
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        "404 Not Found", response=mock_response
    )
    get_mock.return_value = mock_response

    with pytest.raises(APIError) as exc_info:
        recorded_future_scanner.retrieve_scan_results("scan123")

    assert exc_info.value.status_code == 404
    assert "scan123" in str(exc_info.value)
    assert "NOT_FOUND: Sample not found" in str(exc_info.value)


@pytest.mark.parametrize("empty_id", ["", "   ", None])
def test_retrieve_scan_results_empty_scan_id(recorded_future_scanner, empty_id):
    """Test empty or None scan_id raises APIError without calling GET."""
    with patch.object(recorded_future_scanner.session, "get") as mock_get:
        with pytest.raises(APIError):
            recorded_future_scanner.retrieve_scan_results(empty_id)

    mock_get.assert_not_called()
