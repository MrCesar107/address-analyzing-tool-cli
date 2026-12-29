# =========================================
# Address Analyzing Terminal Tool
# By Cesar Augusto Rodriguez Lara
# https://github.com/MrCesar107
# GNU GPL3 License
# =========================================

from src.config.settings import settings
from src.scanners.base_scanner import BaseScanner
from src.core.exceptions import APIError, ConfigurationError
from src.core.logger import logger
import requests

class HybridAnalysisScanner(BaseScanner):
  def __init__(self, api_key: str | None, base_url: str, timeout: int = settings.REQUEST_TIMEOUT):
    super().__init__(api_key, base_url)
    self.timeout = timeout
    headers = {
      "User-Agent": "Falcon Sandbox",
      "Accept": "application/json",
    }
    if self.api_key:
      headers["api-key"] = self.api_key
    self.session.headers.update(headers)

  def _ensure_api_key(self) -> None:
    if not self.api_key or not str(self.api_key).strip():
      raise ConfigurationError("HybridAnalysis API key is not configured.")

  def scan_url(self, url: str) -> dict:
    self._ensure_api_key()
    cleaned_url = url.strip() if isinstance(url, str) else url
    self.validate_url(cleaned_url)
    normalized_url = self._normalize_url(cleaned_url)
    logger.info(f"Scanning URL with HybridAnalysis engine: {normalized_url}")

    try:
      response = self.session.post(
        f"{self.base_url}/quick-scan/url",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={"url": normalized_url, "scan_type": "all"},
        timeout=self.timeout,
      )

      response.raise_for_status()
      return response.json()
    except requests.exceptions.Timeout as e:
      logger.error(f"HybridAnalysis scan timeout for {normalized_url}: {str(e)}")
      raise APIError(
        f"Request timed out while contacting HybridAnalysis API for {normalized_url}.",
        None,
      )
    except requests.exceptions.RequestException as e:
      status_code, detail, val_errors, raw_body = self._extract_error_details(
        getattr(e, "response", None)
      )
      error_msg = (
        f"HybridAnalysis API error (status={status_code}) for '{normalized_url}': "
        f"{detail or str(e)}"
      )
      logger.error(error_msg)
      raise APIError(
        error_msg,
        status_code,
        response_body=raw_body,
        validation_errors=val_errors,
      )

  def retrieve_scan_results(self, scan_id: str) -> dict:
    self._ensure_api_key()
    if not scan_id or not str(scan_id).strip():
      raise APIError("Invalid HybridAnalysis scan_id: scan_id cannot be empty.", None)

    logger.info(f"Retrieving HybridAnalysis scanning results for scan_id: {scan_id}")

    try:
      response = self.session.get(
        f"{self.base_url}/quick-scan/{scan_id}",
        timeout=self.timeout,
      )
      response.raise_for_status()
      return response.json()
    except requests.exceptions.Timeout as e:
      logger.error(f"HybridAnalysis timeout retrieving scan results for {scan_id}: {str(e)}")
      raise APIError(
        f"Request timed out while retrieving HybridAnalysis scan results for {scan_id}.",
        None,
      )
    except requests.exceptions.RequestException as e:
      status_code, detail, val_errors, raw_body = self._extract_error_details(
        getattr(e, "response", None)
      )
      error_msg = (
        f"HybridAnalysis API error retrieving scan '{scan_id}' (status={status_code}): "
        f"{detail or str(e)}"
      )
      logger.error(error_msg)
      raise APIError(
        error_msg,
        status_code,
        response_body=raw_body,
        validation_errors=val_errors,
      )
