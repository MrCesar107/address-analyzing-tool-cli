# =========================================
# Address Analyzing Terminal Tool
# By Cesar Augusto Rodriguez Lara
# https://github.com/MrCesar107
# GNU GPL3 License
# =========================================

import csv
from pathlib import Path
from typing import Any, Dict, List, Set
import schedule
import time
from datetime import datetime
from ..config.settings import settings
from ..core.logger import logger
from ..core.exceptions import APIError


class URLFileProcessor:
  PERMANENT_POLL_ERROR_CODES = {400, 401, 403, 404}
  RF_TERMINAL_STATUSES = {"reported", "completed", "failed"}
  HA_PENDING_STATUSES = {"in-queue", "in-progress"}
  FAILED_SCAN_VALUE = "Failed scan"
  BASE_HEADERS = ("url", "generated_at", "timestamp", "scan_status")

  def __init__(
    self,
    scanners: Dict[str, Any],
    results_file: str = "scan_results.csv",
    poll_interval_seconds: int = settings.POLL_INTERVAL_SECONDS,
    ha_grace_max_polls: int = settings.HA_GRACE_POLLS,
    max_poll_attempts: int = settings.MAX_POLL_ATTEMPTS,
    max_poll_errors: int = settings.MAX_POLL_ERRORS,
  ):
    self.scanners = scanners
    self.results_file = Path(results_file)
    self.control_file = Path("urls_control.txt")
    self.poll_interval_seconds = poll_interval_seconds
    self.ha_grace_max_polls = ha_grace_max_polls
    self.max_poll_attempts = max_poll_attempts
    self.max_poll_errors = max_poll_errors
    self.urls: List[str] = []
    self.control_urls: List[List[Any]] = []
    self.file_control_check = False
    self._cached_results: Dict[tuple[str, str], Dict[str, Any]] = {}
    self._ha_grace_polls: Dict[tuple[str, str], int] = {}
    self._poll_error_counts: Dict[tuple[str, str], int] = {}
    self._timeout_notes: Dict[tuple[str, str], str] = {}
    self._poll_attempts: int = 0

  def _reset_run_state(self) -> None:
    self.urls = []
    self.control_urls = []
    self.file_control_check = False
    self._cached_results = {}
    self._ha_grace_polls = {}
    self._poll_error_counts = {}
    self._timeout_notes = {}
    self._poll_attempts = 0

  @classmethod
  def _is_scan_completed(cls, engine: str, result: Dict[str, Any]) -> bool:
    if not isinstance(result, dict):
      return False
    if engine == 'RecordedFuture':
      if result.get('completed'):
        return True
      status = str(result.get('status') or '').lower()
      return status in cls.RF_TERMINAL_STATUSES
    return bool(result.get('finished', result.get('completed', False)))

  @classmethod
  def _has_pending_ha_subscanners(cls, result: Dict[str, Any]) -> bool:
    if not isinstance(result, dict):
      return False
    scanners = result.get('scanners_v2')
    if not isinstance(scanners, dict):
      return False
    for scanner_data in scanners.values():
      status = (
        scanner_data.get('status')
        if isinstance(scanner_data, dict)
        else scanner_data
      )
      if isinstance(status, str) and status.strip().lower() in cls.HA_PENDING_STATUSES:
        return True
    return False

  def process_file(self, file_path: str) -> None:
    try:
      self._reset_run_state()
      self._read_urls(file_path)
      self._process_urls()
      self._generate_results()
      self._destroy_file_control()
      logger.info("URLs processment completed successfully")
    except Exception as e:
      logger.error(f"Error processing file: {str(e)}")
      raise

  def _read_urls(self, file_path: str) -> None:
    try:
      with open(file_path, 'r', encoding='utf-8-sig') as file:
        raw_urls = [url.strip() for url in file.readlines() if url.strip()]
      self.urls = list(dict.fromkeys(raw_urls))
      duplicates_removed = len(raw_urls) - len(self.urls)
      if duplicates_removed > 0:
        logger.info(f"Removed {duplicates_removed} duplicate URL(s) from input file")
      logger.info(f"{len(self.urls)} URLs read from file")
    except Exception as e:
      logger.error(f"Error reading URLs file: {str(e)}")
      raise

  def _process_urls(self) -> None:
    logger.info("Starting URLs processment...")
    self._initialize_control_file()

    if not self.control_urls or all(
      scan_id == "error" or bool(state)
      for _, _, scan_id, state in self.control_urls
    ):
      self.file_control_check = True
      return

    scheduler = schedule.Scheduler()
    scheduler.every(self.poll_interval_seconds).seconds.do(self._check_scan_status)

    while not self.file_control_check:
      scheduler.run_pending()
      time.sleep(1)

  def _initialize_control_file(self) -> None:
    if not self.control_file.exists() or self.control_file.stat().st_size == 0:
      self._create_new_control_file()
      return

    self._read_control_file()
    if self.urls:
      control_url_set = {entry[1] for entry in self.control_urls}
      input_url_set = set(self.urls)
      if control_url_set != input_url_set:
        logger.warning(
          "Existing control file does not match current input URLs; "
          "starting a fresh control file for this batch."
        )
        self.control_urls = []
        self._create_new_control_file()

  def _create_new_control_file(self) -> None:
    self.control_urls = []
    with open(self.control_file, 'w', newline='', encoding='utf-8') as file:
      writer = csv.writer(file)

      for url in self.urls:
        for engine_name, scanner in self.scanners.items():
          try:
            result = scanner.scan_url(url)
            scan_id = result.get('id')
            if not scan_id:
              raise ValueError(f"Missing scan id in {engine_name} response for {url}")
            api_completed = self._is_scan_completed(engine_name, result)
            if engine_name == 'HybridAnalysis' and api_completed:
              completed = (
                not self._has_pending_ha_subscanners(result)
                or self.ha_grace_max_polls <= 0
              )
            else:
              completed = api_completed
            if completed:
              self._cached_results[(engine_name, scan_id)] = result
            writer.writerow([engine_name, url, scan_id, str(completed).lower()])
            self.control_urls.append([engine_name, url, scan_id, completed])
          except Exception as e:
            logger.error(f"Error while scanning {url} with {engine_name}: {str(e)}")
            error_msg = str(e)
            writer.writerow([engine_name, url, "error", error_msg])
            self.control_urls.append([engine_name, url, "error", error_msg])

  def _read_control_file(self) -> None:
    deduped: Dict[tuple[str, str], List[Any]] = {}

    with open(self.control_file, 'r', encoding='utf-8') as file:
      reader = csv.reader(file)

      for row in reader:
        if len(row) == 4:
          engine, url, scan_id, state = row
          parsed_state: bool | str = state
          if scan_id != "error":
            parsed_state = state.lower() == 'true'
          deduped[(engine, url)] = [engine, url, scan_id, parsed_state]

    self.control_urls = list(deduped.values())

  def _check_scan_status(self) -> type[schedule.CancelJob] | None:
    self._poll_attempts += 1
    updated_control_urls: List[List[Any]] = []
    all_completed = True

    for entry in self.control_urls:
      engine, url, scan_id, state = entry

      if scan_id == "error":
        updated_control_urls.append([engine, url, scan_id, state])
        continue

      if not state:
        try:
          result = self.scanners[engine].retrieve_scan_results(scan_id)
          self._poll_error_counts[(engine, scan_id)] = 0
          self._cached_results[(engine, scan_id)] = result
          api_completed = self._is_scan_completed(engine, result)

          if engine == 'HybridAnalysis' and api_completed:
            if self._has_pending_ha_subscanners(result):
              grace_count = self._ha_grace_polls.get((engine, scan_id), 0) + 1
              self._ha_grace_polls[(engine, scan_id)] = grace_count
              if grace_count <= self.ha_grace_max_polls:
                logger.info(
                  f"HybridAnalysis scan {scan_id} for {url} reports finished=true "
                  f"with sub-scanners still pending; grace poll {grace_count}/{self.ha_grace_max_polls}"
                )
                state = False
              else:
                logger.warning(
                  f"HybridAnalysis scan {scan_id} for {url} still has pending sub-scanners "
                  f"after {self.ha_grace_max_polls} grace poll(s); finalizing with available results"
                )
                state = True
            else:
              state = True
          else:
            state = api_completed
        except APIError as e:
          logger.error(f"Error verifying state for {url}: {str(e)}")
          if e.status_code in self.PERMANENT_POLL_ERROR_CODES:
            updated_control_urls.append([engine, url, "error", str(e)])
            continue
          error_count = self._poll_error_counts.get((engine, scan_id), 0) + 1
          self._poll_error_counts[(engine, scan_id)] = error_count
          if error_count >= self.max_poll_errors:
            fail_msg = f"Failed after {error_count} consecutive poll errors: {str(e)}"
            logger.error(f"Stopping polling for {url} ({engine}): {fail_msg}")
            updated_control_urls.append([engine, url, "error", fail_msg])
            continue
          state = False
        except Exception as e:
          logger.error(f"Error verifying state for {url}: {str(e)}")
          error_count = self._poll_error_counts.get((engine, scan_id), 0) + 1
          self._poll_error_counts[(engine, scan_id)] = error_count
          if error_count >= self.max_poll_errors:
            fail_msg = f"Failed after {error_count} consecutive poll errors: {str(e)}"
            logger.error(f"Stopping polling for {url} ({engine}): {fail_msg}")
            updated_control_urls.append([engine, url, "error", fail_msg])
            continue
          state = False

      updated_control_urls.append([engine, url, scan_id, state])
      all_completed = all_completed and bool(state)

    if not all_completed and self._poll_attempts >= self.max_poll_attempts:
      logger.warning(
        f"Max polling attempts ({self.max_poll_attempts}) reached; "
        f"finalizing remaining incomplete scans."
      )
      finalized_urls: List[List[Any]] = []
      for engine, url, scan_id, state in updated_control_urls:
        if scan_id != "error" and not state:
          timeout_msg = f"Polling timeout after {self.max_poll_attempts} attempts"
          if (engine, scan_id) in self._cached_results:
            self._timeout_notes[(engine, url)] = timeout_msg
            finalized_urls.append([engine, url, scan_id, True])
          else:
            finalized_urls.append([engine, url, "error", timeout_msg])
        else:
          finalized_urls.append([engine, url, scan_id, state])
      updated_control_urls = finalized_urls
      all_completed = True

    with open(self.control_file, 'w', newline='', encoding='utf-8') as file:
      writer = csv.writer(file)
      for engine, url, scan_id, state in updated_control_urls:
        serialized_state = state if scan_id == "error" else str(bool(state)).lower()
        writer.writerow([engine, url, scan_id, serialized_state])

    self.control_urls = updated_control_urls

    if all_completed:
      self.file_control_check = True
      return schedule.CancelJob

    return None

  def _extract_scan_data(
    self,
    engine: str,
    result: Dict[str, Any],
    scan_id: str | None = None,
  ) -> Dict[str, Any]:
    """Extracts and formats scan results from different engines into a standardized format"""
    data: Dict[str, Any] = {}

    if engine == 'RecordedFuture':
      if isinstance(result, dict):
        tasks = result.get('tasks') or {}
        if isinstance(tasks, dict):
          for task_id, task_data in tasks.items():
            if isinstance(task_data, dict):
              # Verify that the task_id starts with the provided scan_id
              if scan_id and not task_id.startswith(scan_id):
                continue

              status = task_data.get('status')
              score = task_data.get('score')
              status = 'No results' if status is None else status
              score = 'No results' if score is None else score
              # Extract the engine name from the task_id
              engine_name = task_id.split('-')[-1]
              data[f'rf_{engine_name}'] = status
              data[f'rf_{engine_name}_score'] = score
        # If no RecordedFuture task data was extracted, add empty default columns
        if not data:
          data['rf_behavioral1'] = 'No results'
          data['rf_behavioral1_score'] = 'No results'
          data['rf_static1'] = 'No results'
          data['rf_static1_score'] = 'No results'
          data['rf_urlscan1'] = 'No results'
          data['rf_urlscan1_score'] = 'No results'
    else:  # HybridAnalysis
      scanners = result.get('scanners_v2') or {}
      if isinstance(scanners, dict):
        for scanner_name, scanner_data in scanners.items():
          if isinstance(scanner_data, dict):
            status = scanner_data.get('status')
          else:
            status = scanner_data
          if status is None or (
            isinstance(status, str)
            and status.strip().lower() in self.HA_PENDING_STATUSES
          ):
            data[f'ha_{scanner_name}'] = 'No results'
          else:
            data[f'ha_{scanner_name}'] = status

    return data

  def _generate_results(self) -> None:
    if not self.control_urls and not self.urls:
      logger.warning("No completed scan results to write.")
      return

    if self.urls:
      ordered_urls = list(dict.fromkeys(self.urls))
    else:
      ordered_urls = list(dict.fromkeys(entry[1] for entry in self.control_urls))

    if not ordered_urls:
      logger.warning("No completed scan results to write.")
      return

    run_datetime = datetime.now(settings.TIMEZONE)
    run_timestamp = int(run_datetime.timestamp())
    formatted_timestamp = run_datetime.strftime(settings.TIMESTAMP_FORMAT)
    url_results: Dict[str, Dict[str, Any]] = {
      url: {
        'url': url,
        'generated_at': run_timestamp,
        'timestamp': formatted_timestamp,
      }
      for url in ordered_urls
    }
    url_errors: Dict[str, List[str]] = {url: [] for url in ordered_urls}
    url_failed_engines: Dict[str, Set[str]] = {url: set() for url in ordered_urls}
    url_timed_out_engines: Dict[str, Set[str]] = {url: set() for url in ordered_urls}
    url_succeeded_engines: Dict[str, Set[str]] = {url: set() for url in ordered_urls}

    for entry in self.control_urls:
      engine, url, scan_id, state = entry
      if url not in url_results:
        url_results[url] = {
          'url': url,
          'generated_at': run_timestamp,
          'timestamp': formatted_timestamp,
        }
        url_errors[url] = []
        url_failed_engines[url] = set()
        url_timed_out_engines[url] = set()
        url_succeeded_engines[url] = set()

      if scan_id == "error":
        url_errors[url].append(f"{engine}: {state}")
        url_failed_engines[url].add(engine)
        continue

      is_timed_out = (engine, url) in self._timeout_notes
      if is_timed_out:
        url_errors[url].append(f"{engine}: {self._timeout_notes[(engine, url)]}")
        url_timed_out_engines[url].add(engine)

      if state:
        try:
          result = self._cached_results.get((engine, scan_id))
          if result is None:
            result = self.scanners[engine].retrieve_scan_results(scan_id)
          if engine == 'RecordedFuture':
            scan_data = self._extract_scan_data(engine, result, scan_id)
          else:
            scan_data = self._extract_scan_data(engine, result)
          url_results[url].update(scan_data)
          if not is_timed_out:
            url_succeeded_engines[url].add(engine)
        except Exception as e:
          logger.error(f"Error processing {engine} results for {url}: {str(e)}")
          url_errors[url].append(f"{engine}: {str(e)}")
          url_failed_engines[url].add(engine)

    has_any_errors = any(url_errors.values())
    results_data: List[Dict[str, Any]] = []
    failed_engines_by_row: List[Set[str]] = []

    for url, row in url_results.items():
      failed_engines = url_failed_engines[url]
      timed_out_engines = url_timed_out_engines[url]
      succeeded_engines = url_succeeded_engines[url]

      if not failed_engines and not timed_out_engines and succeeded_engines:
        row['scan_status'] = 'completed'
      elif not succeeded_engines:
        row['scan_status'] = 'failed'
      else:
        row['scan_status'] = 'partial_failure'

      if has_any_errors:
        row['errors'] = "; ".join(url_errors[url])

      results_data.append(row)
      failed_engines_by_row.append(failed_engines)

    # Define the order of columns using the union of keys across all results
    base_headers = list(self.BASE_HEADERS)
    all_keys = {key for row in results_data for key in row.keys()}
    ha_headers = sorted(h for h in all_keys if h.startswith('ha_'))
    rf_headers = sorted(h for h in all_keys if h.startswith('rf_'))
    extra_headers = ['errors'] if has_any_errors else []

    headers = base_headers + ha_headers + rf_headers + extra_headers
    self._write_results(results_data, headers, failed_engines_by_row=failed_engines_by_row)

  def _write_results(
    self,
    results: List[Dict[str, Any]],
    headers: List[str],
    failed_engines_by_row: List[Set[str]] | None = None,
  ) -> None:
    try:
      # Read the file if it exists
      existing_data: List[Dict[str, Any]] = []
      existing_headers: List[str] = []
      if self.results_file.exists() and self.results_file.stat().st_size > 0:
        with open(self.results_file, 'r', newline='', encoding='utf-8') as file:
          reader = csv.DictReader(file)
          existing_headers = list(reader.fieldnames or [])
          existing_data = list(reader)

      # Combine existing headers with new headers to preserve columns across runs
      base_headers = list(self.BASE_HEADERS)
      all_header_set = set(existing_headers) | set(headers)
      ha_headers = sorted(h for h in all_header_set if h.startswith('ha_'))
      rf_headers = sorted(h for h in all_header_set if h.startswith('rf_'))
      extra_headers = list(dict.fromkeys(
        h for h in existing_headers + headers
        if h not in base_headers
        and not h.startswith('ha_')
        and not h.startswith('rf_')
        and h != 'errors'
      ))
      if 'errors' in all_header_set:
        extra_headers.append('errors')
      merged_headers = base_headers + ha_headers + rf_headers + extra_headers

      row_failures = failed_engines_by_row or [set() for _ in results]

      # Write historical results followed by new results
      with open(self.results_file, 'w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=merged_headers)
        writer.writeheader()

        for row in existing_data:
          row_data: Dict[str, Any] = {}
          for header in merged_headers:
            val = row.get(header)
            if header == 'errors':
              row_data[header] = '' if val is None else val
            elif header in ('scan_status', 'timestamp'):
              row_data[header] = 'N/A' if (val is None or val == '') else val
            else:
              row_data[header] = 'No results' if (val is None or val == '') else val
          writer.writerow(row_data)

        for row, failed_engines in zip(results, row_failures):
          row_data = {}
          for header in merged_headers:
            val = row.get(header)
            if header == 'errors':
              row_data[header] = '' if val is None else val
            elif header in ('scan_status', 'timestamp'):
              row_data[header] = 'N/A' if (val is None or val == '') else val
            elif val is not None and val != '':
              row_data[header] = val
            elif header.startswith('ha_') and 'HybridAnalysis' in failed_engines:
              row_data[header] = self.FAILED_SCAN_VALUE
            elif header.startswith('rf_') and 'RecordedFuture' in failed_engines:
              row_data[header] = self.FAILED_SCAN_VALUE
            else:
              row_data[header] = 'No results'
          writer.writerow(row_data)

      logger.info(f"Results written in {self.results_file}")
    except Exception as e:
      logger.error(f"Error writing results: {str(e)}")
      raise

  def _destroy_file_control(self) -> None:
    try:
      if self.control_file.exists():
        self.control_file.unlink()
        logger.info("Control file deleted successfully")
      else:
        logger.warning("File control not found or doesn't exist.")
    except Exception as e:
      logger.error(f"An error ocurred while eliminating control file: {str(e)}")
      raise
