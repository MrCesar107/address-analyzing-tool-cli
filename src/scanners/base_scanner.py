# =========================================
# Address Analyzing Terminal Tool
# By Cesar Augusto Rodriguez Lara
# https://github.com/MrCesar107
# GNU GPL3 License
# =========================================

from abc import ABC, abstractmethod
from urllib.parse import quote, urlsplit, urlunsplit
import requests
import validators
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from src.config.settings import settings
from src.core.exceptions import InvalidURLError


class BaseScanner(ABC):
    def __init__(self, api_key: str | None, base_url: str):
        self.api_key = api_key
        self.base_url = base_url
        self.session = self._configure_session()

    def _configure_session(self):
        """Configure a requests session with retry logic and timeout."""
        session = requests.Session()
        retries = Retry(
            total=settings.MAX_RETRIES,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "POST"],
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retries)
        session.mount("https://", adapter)
        return session

    def validate_url(self, url: str):
        if not isinstance(url, str) or not url.strip():
            raise InvalidURLError(f"Invalid URL: {url}")

        parsed = urlsplit(url)
        if parsed.scheme.lower() != "https":
            raise InvalidURLError(
                f"Invalid URL (only https scheme is supported): {url}"
            )

        if not validators.url(url, private=False):
            raise InvalidURLError(
                f"Invalid or private/non-public URL: {url}"
            )

    @staticmethod
    def _normalize_url(url: str) -> str:
        """Normalize URL (IDN punycode host, IPv6 brackets, safe UTF-8 percent-encoding)."""
        parts = urlsplit(url.strip())
        hostname = parts.hostname or ""
        try:
            ascii_host = hostname.encode("idna").decode("ascii")
        except UnicodeError:
            ascii_host = hostname

        if ":" in ascii_host and not ascii_host.startswith("["):
            ascii_host = f"[{ascii_host}]"

        netloc = ascii_host
        if parts.username is not None:
            userinfo = (
                parts.username
                if parts.password is None
                else f"{parts.username}:{parts.password}"
            )
            netloc = f"{userinfo}@{netloc}"
        if parts.port is not None:
            netloc = f"{netloc}:{parts.port}"

        path = quote(parts.path, safe="/:@!$&'()*+,;=-._~%")
        query = quote(parts.query, safe="=&/:@!$'()*+,;?-._~%")
        fragment = quote(parts.fragment, safe="/:@!$&'()*+,;=?-._~%")
        return urlunsplit((parts.scheme.lower(), netloc, path, query, fragment))

    @staticmethod
    def _extract_error_details(response):
        """Extract (status_code, detail_message, validation_errors, raw_body) from an HTTP response."""
        if response is None:
            return None, None, None, None

        status_code = getattr(response, "status_code", None)
        raw_body = getattr(response, "text", None)
        detail_message = None
        validation_errors = None

        try:
            payload = response.json()
            if isinstance(payload, dict):
                error_code = payload.get("error")
                message = payload.get("message")
                if error_code and message:
                    detail_message = f"{error_code}: {message}"
                else:
                    detail_message = message or (str(error_code) if error_code else None)

                raw_val_errors = payload.get("validation_errors")
                if isinstance(raw_val_errors, list):
                    validation_errors = raw_val_errors
                    formatted_fields = []
                    for item in raw_val_errors:
                        if isinstance(item, dict):
                            field = item.get("field", "unknown")
                            errs = item.get("errors", [])
                            if isinstance(errs, list):
                                formatted_fields.append(
                                    f"{field}: {', '.join(map(str, errs))}"
                                )
                            else:
                                formatted_fields.append(f"{field}: {errs}")
                    if formatted_fields:
                        fields_str = "; ".join(formatted_fields)
                        detail_message = (
                            f"{detail_message} [{fields_str}]"
                            if detail_message
                            else fields_str
                        )
        except ValueError:
            pass

        if not detail_message and isinstance(raw_body, str) and raw_body.strip():
            detail_message = raw_body.strip()[:500]

        return status_code, detail_message, validation_errors, raw_body

    @abstractmethod
    def scan_url(self, url: str) -> dict:
        pass

    @abstractmethod
    def retrieve_scan_results(self, scan_id: str) -> dict:
        pass
