# =========================================
# Address Analyzing Terminal Tool
# By Cesar Augusto Rodriguez Lara
# https://github.com/MrCesar107
# GNU GPL3 License
# =========================================

from src.config.settings import settings
from src.scanners.hybrid_analysis import HybridAnalysisScanner
from src.scanners.recorded_future import RecordedFutureScanner
from src.scanners.base_scanner import BaseScanner
from src.core.exceptions import ConfigurationError

class ScannerFactory:
  _engines: dict[str, type[BaseScanner]] = {
    "HybridAnalysis": HybridAnalysisScanner,
    "RecordedFuture": RecordedFutureScanner
  }

  @classmethod
  def create_scanner(cls, engine: str) -> BaseScanner:
    if engine not in cls._engines:
      raise ConfigurationError(f"Scanner {engine} is not supported")

    config = settings.get_scanner_config(engine)
    return cls._engines[engine](config["api_key_env"], config["base_url"])

  @classmethod
  def list_engines(cls) -> list[str]:
    return list(cls._engines.keys())
