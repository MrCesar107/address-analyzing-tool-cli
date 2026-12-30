"""Tests for URLFileProcessor using real file operations."""
import csv
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
import pytz
from src.config.settings import settings
from src.utils.url_file_processor import URLFileProcessor


def setup_control_file(file_path, entries):
    """Helper to create a control file with the given entries."""
    with open(file_path, 'w', newline='') as f:
        writer = csv.writer(f)
        for entry in entries:
            writer.writerow(entry)


def test_create_new_control_file():
    """Test creation of a new control file using real file operations."""
    mock_scanners = {"RecordedFuture": MagicMock()}
    mock_scanners["RecordedFuture"].scan_url.return_value = {"id": "scan123", "completed": False}
    processor = URLFileProcessor(scanners=mock_scanners)
    processor.urls = ["https://example.com"]
    
    # Create a temporary directory and file
    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        
        # Override the control_file attribute
        processor.control_file = control_file_path
        
        # Ensure control file doesn't exist initially
        assert not os.path.exists(control_file_path)
        
        # Call the method
        processor._create_new_control_file()
        
        # Verify the file content
        with open(control_file_path, 'r', newline='') as f:
            reader = csv.reader(f)
            rows = list(reader)
            assert len(rows) == 1
            assert rows[0][0] == "RecordedFuture"
            assert rows[0][1] == "https://example.com"
            assert rows[0][2] == "scan123"
            assert rows[0][3] == "false"


def test_read_control_file():
    """Test reading an existing control file using real file operations."""
    mock_scanners = {"RecordedFuture": MagicMock()}
    
    # Create a temporary directory and file
    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        
        # Set up the file
        setup_control_file(control_file_path, [["RecordedFuture", "https://example.com", "scan123", "false"]])
        
        # Override the control_file attribute
        processor = URLFileProcessor(scanners=mock_scanners)
        processor.control_file = control_file_path
        
        # Call the method
        processor._read_control_file()
        
        assert len(processor.control_urls) == 1
        assert processor.control_urls[0][0] == "RecordedFuture"
        assert processor.control_urls[0][1] == "https://example.com"
        assert processor.control_urls[0][2] == "scan123"
        assert processor.control_urls[0][3] is False


def test_read_control_file_with_multiple_entries():
    """Test reading a control file with multiple entries."""
    mock_scanners = {"RecordedFuture": MagicMock()}
    
    # Create a temporary directory and file
    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        
        # Set up the file with multiple entries
        setup_control_file(control_file_path, [
            ["RecordedFuture", "https://example.com", "scan123", "false"],
            ["RecordedFuture", "https://test.com", "scan456", "true"],
        ])
        
        # Override the control_file attribute
        processor = URLFileProcessor(scanners=mock_scanners)
        processor.control_file = control_file_path
        
        # Call the method
        processor._read_control_file()
        
        assert len(processor.control_urls) == 2
        assert processor.control_urls[0][3] is False
        assert processor.control_urls[1][3] is True


def test_check_scan_status_with_error():
    """Test handling of scan status verification errors using real file operations."""
    mock_scanners = {"RecordedFuture": MagicMock()}
    mock_scanners["RecordedFuture"].retrieve_scan_results.side_effect = Exception("API failed")
    
    # Create a temporary directory and file
    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        
        # Set up the file
        setup_control_file(control_file_path, [["RecordedFuture", "https://example.com", "scan123", "false"]])
        
        # Override the control_file attribute
        processor = URLFileProcessor(scanners=mock_scanners)
        processor.control_file = control_file_path
        processor.control_urls = [["RecordedFuture", "https://example.com", "scan123", False]]
        
        # Call the method
        processor._check_scan_status()
        
        # Verify the state remains False
        assert len(processor.control_urls) == 1
        assert processor.control_urls[0][0] == "RecordedFuture"
        assert processor.control_urls[0][1] == "https://example.com"
        assert processor.control_urls[0][2] == "scan123"
        assert processor.control_urls[0][3] is False


def test_create_new_control_file_stores_bool_and_polls():
    """Verify _create_new_control_file stores boolean False so _check_scan_status actually polls."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    mock_scanners["HybridAnalysis"].scan_url.return_value = {"id": "ha123", "finished": False}
    mock_scanners["HybridAnalysis"].retrieve_scan_results.return_value = {"id": "ha123", "finished": True}

    processor = URLFileProcessor(scanners=mock_scanners)
    processor.urls = ["https://example.com"]

    with tempfile.TemporaryDirectory() as temp_dir:
        processor.control_file = Path(temp_dir) / "urls_control.txt"
        processor._create_new_control_file()

        assert processor.control_urls == [["HybridAnalysis", "https://example.com", "ha123", False]]

        processor._check_scan_status()

        mock_scanners["HybridAnalysis"].retrieve_scan_results.assert_called_once_with("ha123")
        assert processor.control_urls == [["HybridAnalysis", "https://example.com", "ha123", True]]
        assert processor.file_control_check is True


def test_create_new_control_file_missing_scan_id_records_error():
    """Verify missing scan id in API response is logged as an error row rather than polling None."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    mock_scanners["HybridAnalysis"].scan_url.return_value = {"finished": False}

    processor = URLFileProcessor(scanners=mock_scanners)
    processor.urls = ["https://example.com"]

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        processor.control_file = control_file_path
        processor._create_new_control_file()

        assert len(processor.control_urls) == 1
        assert processor.control_urls[0][0] == "HybridAnalysis"
        assert processor.control_urls[0][1] == "https://example.com"
        assert processor.control_urls[0][2] == "error"
        assert "Missing scan id" in processor.control_urls[0][3]
        with open(control_file_path, 'r', newline='') as f:
            rows = list(csv.reader(f))
            assert len(rows) == 1
            assert rows[0][2] == "error"
            assert "Missing scan id" in rows[0][3]


def test_check_scan_status_resumed_with_error_row_completes():
    """Verify resuming a control file containing an error row completes without looping forever."""
    mock_scanners = {
        "HybridAnalysis": MagicMock(),
        "RecordedFuture": MagicMock(),
    }
    mock_scanners["RecordedFuture"].retrieve_scan_results.return_value = {"completed": True}

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        setup_control_file(control_file_path, [
            ["HybridAnalysis", "https://bad.example.com", "error", "HybridAnalysis API error (status=400)"],
            ["RecordedFuture", "https://bad.example.com", "rf123", "false"],
        ])

        processor = URLFileProcessor(scanners=mock_scanners)
        processor.control_file = control_file_path
        processor._read_control_file()
        processor._check_scan_status()

        mock_scanners["HybridAnalysis"].retrieve_scan_results.assert_not_called()
        mock_scanners["RecordedFuture"].retrieve_scan_results.assert_called_once_with("rf123")
        assert processor.file_control_check is True

        with open(control_file_path, 'r', newline='') as f:
            rows = list(csv.reader(f))
            assert rows[0] == [
                "HybridAnalysis",
                "https://bad.example.com",
                "error",
                "HybridAnalysis API error (status=400)",
            ]
            assert rows[1] == ["RecordedFuture", "https://bad.example.com", "rf123", "true"]


def test_generate_results_preserves_ha_headers_when_first_url_failed():
    """Verify a HybridAnalysis 400 on the first URL does not drop ha_* columns for other URLs."""
    mock_scanners = {
        "RecordedFuture": MagicMock(),
        "HybridAnalysis": MagicMock(),
    }
    mock_scanners["RecordedFuture"].retrieve_scan_results.side_effect = [
        {"tasks": {"rf1-static1": {"status": "clean", "score": 1}}},
        {"tasks": {"rf2-static1": {"status": "clean", "score": 2}}},
    ]
    mock_scanners["HybridAnalysis"].retrieve_scan_results.return_value = {
        "scanners_v2": {"crowdstrike_ml": {"status": "no-result"}}
    }

    with tempfile.TemporaryDirectory() as temp_dir:
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.control_urls = [
            ["RecordedFuture", "https://first.example.com", "rf1", True],
            ["HybridAnalysis", "https://first.example.com", "error", "400 Bad Request"],
            ["RecordedFuture", "https://second.example.com", "rf2", True],
            ["HybridAnalysis", "https://second.example.com", "ha2", True],
        ]

        processor._generate_results()

        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            assert reader.fieldnames is not None
            assert "ha_crowdstrike_ml" in reader.fieldnames
            assert "rf_static1" in reader.fieldnames
            assert "scan_status" in reader.fieldnames
            assert "errors" in reader.fieldnames
            rows = list(reader)
            assert len(rows) == 2
            assert rows[0]["scan_status"] == "partial_failure"
            assert rows[0]["ha_crowdstrike_ml"] == "Failed scan"
            assert "400 Bad Request" in rows[0]["errors"]
            assert rows[1]["scan_status"] == "completed"
            assert rows[1]["ha_crowdstrike_ml"] == "no-result"
            assert rows[1]["errors"] == ""


def test_generate_results_empty_control_urls_does_not_crash():
    """Verify _generate_results returns cleanly when no scan entries exist."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    with tempfile.TemporaryDirectory() as temp_dir:
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.control_urls = []

        processor._generate_results()
        assert not results_path.exists()


def test_generate_results_all_engines_failed_writes_failed_row():
    """Verify a URL failing all engines still gets a row marked failed with error details."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    with tempfile.TemporaryDirectory() as temp_dir:
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.control_urls = [
            ["HybridAnalysis", "https://bad.example.com", "error", "400 Bad Request"]
        ]

        processor._generate_results()
        assert results_path.exists()
        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 1
            assert rows[0]["url"] == "https://bad.example.com"
            assert rows[0]["scan_status"] == "failed"
            assert "HybridAnalysis: 400 Bad Request" in rows[0]["errors"]


def test_extract_scan_data_handles_null_scanners_v2():
    """Verify _extract_scan_data safely handles scanners_v2: null."""
    processor = URLFileProcessor(scanners={})
    assert processor._extract_scan_data("HybridAnalysis", {"scanners_v2": None}) == {}


def test_read_urls_strips_utf8_bom():
    """Verify _read_urls strips a leading UTF-8 BOM from input files."""
    processor = URLFileProcessor(scanners={})
    with tempfile.TemporaryDirectory() as temp_dir:
        urls_file = os.path.join(temp_dir, "urls.txt")
        with open(urls_file, 'w', encoding='utf-8-sig') as f:
            f.write("https://example.com\nhttps://example.org\n")

        processor._read_urls(urls_file)
        assert processor.urls == ["https://example.com", "https://example.org"]


@pytest.mark.parametrize(
    "rf_response",
    [
        {"status": "reported", "tasks": {}},
        {"status": "failed"},
        {"status": "pending", "completed": "2026-01-01T00:00:00Z"},
    ],
)
def test_check_scan_status_recorded_future_terminal_states(rf_response):
    """Verify RecordedFuture terminal states (reported, failed, completed timestamp) end polling."""
    mock_scanners = {"RecordedFuture": MagicMock()}
    mock_scanners["RecordedFuture"].retrieve_scan_results.return_value = rf_response

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        processor = URLFileProcessor(scanners=mock_scanners)
        processor.control_file = control_file_path
        processor.control_urls = [["RecordedFuture", "https://example.com", "rf123", False]]

        processor._check_scan_status()

        assert processor.control_urls == [["RecordedFuture", "https://example.com", "rf123", True]]
        assert processor.file_control_check is True


def test_check_scan_status_permanent_4xx_stops_polling_while_5xx_retries():
    """Verify permanent 4xx APIError marks entry as error while transient 5xx keeps retrying."""
    from src.core.exceptions import APIError

    mock_scanners = {
        "RecordedFuture": MagicMock(),
        "HybridAnalysis": MagicMock(),
    }
    mock_scanners["RecordedFuture"].retrieve_scan_results.side_effect = APIError(
        "NOT_FOUND: Sample not found", 404
    )
    mock_scanners["HybridAnalysis"].retrieve_scan_results.side_effect = APIError(
        "Service unavailable", 503
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        processor = URLFileProcessor(scanners=mock_scanners)
        processor.control_file = control_file_path
        processor.control_urls = [
            ["RecordedFuture", "https://example.com", "rf_missing", False],
            ["HybridAnalysis", "https://example.com", "ha_temp", False],
        ]

        processor._check_scan_status()

        assert processor.control_urls[0][2] == "error"
        assert "NOT_FOUND" in processor.control_urls[0][3]
        assert processor.control_urls[1] == ["HybridAnalysis", "https://example.com", "ha_temp", False]
        assert processor.file_control_check is False


def test_generate_results_reuses_cached_poll_results():
    """Verify _generate_results reuses cached results from _check_scan_status without duplicate GETs."""
    mock_scanners = {"RecordedFuture": MagicMock()}
    mock_scanners["RecordedFuture"].retrieve_scan_results.return_value = {
        "status": "reported",
        "completed": "2026-01-01T00:00:00Z",
        "tasks": {"rf1-static1": {"status": "reported", "score": 0}},
    }

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.control_file = control_file_path
        processor.control_urls = [["RecordedFuture", "https://example.com", "rf1", False]]

        processor._check_scan_status()
        processor._generate_results()

        # retrieve_scan_results called only once (during polling), not duplicated in _generate_results
        mock_scanners["RecordedFuture"].retrieve_scan_results.assert_called_once_with("rf1")
        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 1
            assert rows[0]["rf_static1"] == "reported"
            assert rows[0]["rf_static1_score"] == "0"


def test_extract_scan_data_recorded_future_null_score_zero_and_mismatch():
    """Verify score=0 is preserved, score=None becomes 'No results', and mismatched tasks fall back."""
    processor = URLFileProcessor(scanners={})

    extracted = processor._extract_scan_data(
        "RecordedFuture",
        {
            "tasks": {
                "rf1-behavioral1": {"status": "reported", "score": 0},
                "rf1-static1": {"status": "reported", "score": None},
            }
        },
        scan_id="rf1",
    )
    assert extracted == {
        "rf_behavioral1": "reported",
        "rf_behavioral1_score": 0,
        "rf_static1": "reported",
        "rf_static1_score": "No results",
    }

    fallback = processor._extract_scan_data(
        "RecordedFuture",
        {"tasks": {"other_id-static1": {"status": "reported", "score": 5}}},
        scan_id="rf1",
    )
    assert fallback == {
        "rf_behavioral1": "No results",
        "rf_behavioral1_score": "No results",
        "rf_static1": "No results",
        "rf_static1_score": "No results",
        "rf_urlscan1": "No results",
        "rf_urlscan1_score": "No results",
    }


def test_read_urls_deduplicates_preserving_order():
    """Verify _read_urls removes duplicate URLs while preserving first-seen order."""
    processor = URLFileProcessor(scanners={})
    with tempfile.TemporaryDirectory() as temp_dir:
        urls_file = os.path.join(temp_dir, "urls.txt")
        with open(urls_file, 'w', encoding='utf-8') as f:
            f.write(
                "https://first.example.com\n"
                "https://second.example.com\n"
                "https://first.example.com\n"
                "\n"
                "  https://third.example.com  \n"
                "https://second.example.com\n"
            )

        processor._read_urls(urls_file)
        assert processor.urls == [
            "https://first.example.com",
            "https://second.example.com",
            "https://third.example.com",
        ]


def test_initialize_control_file_resumes_matching_and_replaces_stale():
    """Verify matching control files resume while stale mismatched control files are replaced."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    mock_scanners["HybridAnalysis"].scan_url.return_value = {"id": "ha_new", "finished": False}

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        setup_control_file(control_file_path, [
            ["HybridAnalysis", "https://old.example.com", "ha_old", "false"],
        ])

        # Matching input resumes without calling scan_url
        resuming_processor = URLFileProcessor(scanners=mock_scanners)
        resuming_processor.control_file = control_file_path
        resuming_processor.urls = ["https://old.example.com"]
        resuming_processor._initialize_control_file()

        mock_scanners["HybridAnalysis"].scan_url.assert_not_called()
        assert resuming_processor.control_urls == [
            ["HybridAnalysis", "https://old.example.com", "ha_old", False]
        ]

        # Mismatched input discards stale control file and creates fresh entries
        fresh_processor = URLFileProcessor(scanners=mock_scanners)
        fresh_processor.control_file = control_file_path
        fresh_processor.urls = ["https://new.example.com"]
        fresh_processor._initialize_control_file()

        mock_scanners["HybridAnalysis"].scan_url.assert_called_once_with("https://new.example.com")
        assert fresh_processor.control_urls == [
            ["HybridAnalysis", "https://new.example.com", "ha_new", False]
        ]


def test_read_control_file_deduplicates_engine_url_pairs():
    """Verify _read_control_file keeps only the latest entry per (engine, url) pair."""
    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        setup_control_file(control_file_path, [
            ["HybridAnalysis", "https://example.com", "ha1", "false"],
            ["HybridAnalysis", "https://example.com", "ha1", "true"],
        ])

        processor = URLFileProcessor(scanners={"HybridAnalysis": MagicMock()})
        processor.control_file = control_file_path
        processor._read_control_file()

        assert processor.control_urls == [
            ["HybridAnalysis", "https://example.com", "ha1", True]
        ]


def test_check_scan_status_ha_grace_polls_wait_for_subscanners_then_complete():
    """Verify HA finished=true with pending sub-scanners waits during grace polls and finishes once resolved."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    mock_scanners["HybridAnalysis"].retrieve_scan_results.side_effect = [
        {
            "id": "ha1",
            "finished": True,
            "scanners_v2": {
                "virustotal": {"status": "clean"},
                "urlscan_io": {"status": "in-queue"},
            },
        },
        {
            "id": "ha1",
            "finished": True,
            "scanners_v2": {
                "virustotal": {"status": "clean"},
                "urlscan_io": {"status": "malicious"},
            },
        },
    ]

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(
            scanners=mock_scanners,
            results_file=str(results_path),
            ha_grace_max_polls=3,
        )
        processor.control_file = control_file_path
        processor.control_urls = [["HybridAnalysis", "https://example.com", "ha1", False]]

        # First poll sees finished=true + in-queue -> triggers grace poll 1/3
        processor._check_scan_status()
        assert processor.control_urls[0][3] is False
        assert processor.file_control_check is False

        # Second poll sees urlscan_io resolved -> marks completed immediately
        processor._check_scan_status()
        assert processor.control_urls[0][3] is True
        assert processor.file_control_check is True

        processor._generate_results()
        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 1
            assert rows[0]["scan_status"] == "completed"
            assert rows[0]["ha_urlscan_io"] == "malicious"
            assert rows[0]["ha_virustotal"] == "clean"


def test_check_scan_status_ha_grace_polls_exhausted_finalizes_and_normalizes_in_queue():
    """Verify HA finalizes after grace_max_polls extra polls and normalizes stuck in-queue/in-progress."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    stuck_payload = {
        "id": "ha1",
        "finished": True,
        "scanners_v2": {
            "virustotal": {"status": "clean"},
            "crowdstrike_ml": {"status": "no-result"},
            "urlscan_io": {"status": "in-queue"},
            "metadefender": {"status": "in-progress"},
        },
    }
    mock_scanners["HybridAnalysis"].retrieve_scan_results.return_value = stuck_payload

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(
            scanners=mock_scanners,
            results_file=str(results_path),
            ha_grace_max_polls=2,
        )
        processor.control_file = control_file_path
        processor.control_urls = [["HybridAnalysis", "https://example.com", "ha1", False]]

        # Initial finished=true + 2 extra grace polls (3 calls total: grace_count 1, 2 -> False; 3 -> True)
        processor._check_scan_status()
        assert processor.file_control_check is False
        processor._check_scan_status()
        assert processor.file_control_check is False
        processor._check_scan_status()
        assert processor.file_control_check is True
        assert processor.control_urls[0][3] is True

        processor._generate_results()
        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 1
            assert rows[0]["scan_status"] == "completed"
            assert rows[0]["ha_virustotal"] == "clean"
            assert rows[0]["ha_crowdstrike_ml"] == "no-result"
            assert rows[0]["ha_urlscan_io"] == "No results"
            assert rows[0]["ha_metadefender"] == "No results"


def test_check_scan_status_repeated_transient_errors_fail_after_max_poll_errors():
    """Verify transient poll errors stop after max_poll_errors consecutive failures and reset on success."""
    from src.core.exceptions import APIError

    mock_scanners = {
        "HybridAnalysis": MagicMock(),
        "RecordedFuture": MagicMock(),
    }
    # HybridAnalysis fails 3 consecutive times -> marked error on 3rd attempt
    mock_scanners["HybridAnalysis"].retrieve_scan_results.side_effect = [
        APIError("503 Service Unavailable", 503),
        APIError("503 Service Unavailable", 503),
        APIError("503 Service Unavailable", 503),
    ]
    # RecordedFuture fails twice, succeeds (still pending, resetting counter), fails twice, then finishes
    mock_scanners["RecordedFuture"].retrieve_scan_results.side_effect = [
        APIError("502 Bad Gateway", 502),
        APIError("502 Bad Gateway", 502),
        {"status": "pending"},
        APIError("502 Bad Gateway", 502),
        APIError("502 Bad Gateway", 502),
        {"status": "reported", "tasks": {"rf1-static1": {"status": "reported", "score": 2}}},
    ]

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(
            scanners=mock_scanners,
            results_file=str(results_path),
            max_poll_errors=3,
            max_poll_attempts=10,
        )
        processor.control_file = control_file_path
        processor.control_urls = [
            ["HybridAnalysis", "https://example.com", "ha1", False],
            ["RecordedFuture", "https://example.com", "rf1", False],
        ]

        # Polls 1 & 2: both still retrying
        processor._check_scan_status()
        assert processor.control_urls[0][2] == "ha1"
        assert processor.control_urls[1][2] == "rf1"
        processor._check_scan_status()
        assert processor.control_urls[0][2] == "ha1"
        assert processor.control_urls[1][2] == "rf1"

        # Poll 3: HA hits 3 consecutive errors -> marked error; RF succeeds (pending) -> resets counter
        processor._check_scan_status()
        assert processor.control_urls[0][2] == "error"
        assert "Failed after 3 consecutive poll errors" in processor.control_urls[0][3]
        assert processor.control_urls[1] == ["RecordedFuture", "https://example.com", "rf1", False]
        assert processor.file_control_check is False

        # Polls 4 & 5: RF fails twice (still below 3 because counter reset on poll 3)
        processor._check_scan_status()
        processor._check_scan_status()
        assert processor.control_urls[1] == ["RecordedFuture", "https://example.com", "rf1", False]

        # Poll 6: RF completes -> entire batch completes
        processor._check_scan_status()
        assert processor.file_control_check is True
        assert mock_scanners["HybridAnalysis"].retrieve_scan_results.call_count == 3

        processor._generate_results()
        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 1
            assert rows[0]["scan_status"] == "partial_failure"
            assert rows[0]["rf_static1"] == "reported"
            assert rows[0]["rf_static1_score"] == "2"
            assert "Failed after 3 consecutive poll errors" in rows[0]["errors"]


def test_check_scan_status_max_poll_attempts_prevents_infinite_loop():
    """Verify max_poll_attempts terminates polling cleanly for both cached and uncached entries."""
    from src.core.exceptions import APIError

    mock_scanners = {
        "HybridAnalysis": MagicMock(),
        "RecordedFuture": MagicMock(),
    }
    mock_scanners["HybridAnalysis"].retrieve_scan_results.return_value = {
        "id": "ha1",
        "finished": False,
        "scanners_v2": {
            "virustotal": {"status": "clean"},
            "urlscan_io": {"status": "in-queue"},
        },
    }
    mock_scanners["RecordedFuture"].retrieve_scan_results.side_effect = APIError(
        "Temporary 503", 503
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = Path(temp_dir) / "urls_control.txt"
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(
            scanners=mock_scanners,
            results_file=str(results_path),
            max_poll_attempts=2,
            max_poll_errors=5,
        )
        processor.control_file = control_file_path
        processor.control_urls = [
            ["HybridAnalysis", "https://example.com", "ha1", False],
            ["RecordedFuture", "https://example.com", "rf1", False],
        ]

        processor._check_scan_status()
        assert processor.file_control_check is False

        # Second poll hits max_poll_attempts=2 -> finalizes both entries
        processor._check_scan_status()
        assert processor.file_control_check is True
        assert processor.control_urls[0] == ["HybridAnalysis", "https://example.com", "ha1", True]
        assert processor.control_urls[1][2] == "error"
        assert "Polling timeout after 2 attempts" in processor.control_urls[1][3]

        processor._generate_results()
        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 1
            assert rows[0]["scan_status"] == "failed"
            assert rows[0]["ha_virustotal"] == "clean"
            assert rows[0]["ha_urlscan_io"] == "No results"
            assert "HybridAnalysis: Polling timeout after 2 attempts" in rows[0]["errors"]
            assert "RecordedFuture: Polling timeout after 2 attempts" in rows[0]["errors"]


def test_process_urls_skips_wait_when_already_completed():
    """Verify _process_urls exits immediately without polling sleep when all scans complete on submit."""
    mock_scanners = {"HybridAnalysis": MagicMock()}
    mock_scanners["HybridAnalysis"].scan_url.return_value = {
        "id": "ha_cached",
        "finished": True,
        "scanners_v2": {"virustotal": {"status": "clean"}},
    }

    with tempfile.TemporaryDirectory() as temp_dir:
        processor = URLFileProcessor(
            scanners=mock_scanners,
            poll_interval_seconds=300,
        )
        processor.control_file = Path(temp_dir) / "urls_control.txt"
        processor.urls = ["https://cached.example.com"]

        processor._process_urls()

        assert processor.file_control_check is True
        mock_scanners["HybridAnalysis"].retrieve_scan_results.assert_not_called()
        assert ("HybridAnalysis", "ha_cached") in processor._cached_results


def test_write_results_appends_history_with_exact_x_rows_per_run():
    """Verify historical append across runs, legacy scan_status backfill, and 'Failed scan' on inherited columns."""
    with tempfile.TemporaryDirectory() as temp_dir:
        results_path = Path(temp_dir) / "scan_results.csv"

        # Seed a legacy CSV from an older run (without scan_status or errors columns)
        with open(results_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["url", "generated_at", "ha_crowdstrike_ml", "rf_static1", "rf_static1_score"],
            )
            writer.writeheader()
            writer.writerow({
                "url": "https://target.example.com",
                "generated_at": "1700000000",
                "ha_crowdstrike_ml": "no-result",
                "rf_static1": "reported",
                "rf_static1_score": "0",
            })

        # Run 2: same URL now has HA failure while RF reports score 8 (no ha_* discovered in Run 2)
        mock_scanners = {
            "HybridAnalysis": MagicMock(),
            "RecordedFuture": MagicMock(),
        }
        mock_scanners["RecordedFuture"].retrieve_scan_results.return_value = {
            "status": "reported",
            "tasks": {"rf2-static1": {"status": "reported", "score": 8}},
        }

        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.urls = ["https://target.example.com"]
        processor.control_urls = [
            ["HybridAnalysis", "https://target.example.com", "error", "Failed after 3 consecutive poll errors: 503"],
            ["RecordedFuture", "https://target.example.com", "rf2", True],
        ]
        processor._generate_results()

        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 2

            # Historical Run 1 row preserved with legacy scan_status='N/A', timestamp='N/A', and empty errors
            assert rows[0]["url"] == "https://target.example.com"
            assert rows[0]["generated_at"] == "1700000000"
            assert rows[0]["timestamp"] == "N/A"
            assert rows[0]["scan_status"] == "N/A"
            assert rows[0]["ha_crowdstrike_ml"] == "no-result"
            assert rows[0]["rf_static1_score"] == "0"
            assert rows[0]["errors"] == ""

            # New Run 2 row appended below, inheriting 'Failed scan' on ha_crowdstrike_ml
            assert rows[1]["url"] == "https://target.example.com"
            assert re.fullmatch(r"\d{2}/\d{2}/\d{2} \d{2}:\d{2}", rows[1]["timestamp"])
            assert rows[1]["timestamp"] == datetime.fromtimestamp(
                int(rows[1]["generated_at"]),
                settings.TIMEZONE,
            ).strftime(settings.TIMESTAMP_FORMAT)
            assert rows[1]["scan_status"] == "partial_failure"
            assert rows[1]["ha_crowdstrike_ml"] == "Failed scan"
            assert rows[1]["rf_static1"] == "reported"
            assert rows[1]["rf_static1_score"] == "8"
            assert "HybridAnalysis: Failed after 3 consecutive poll errors" in rows[1]["errors"]


def test_process_file_end_to_end_exact_x_rows_with_duplicates_and_failures():
    """Verify full process_file flow outputs exact X unique rows in input order and cleans up control file."""
    from src.core.exceptions import APIError

    mock_ha = MagicMock()
    mock_rf = MagicMock()

    def ha_scan(url):
        if url == "https://good.example.com":
            return {"id": "ha_good", "finished": True, "scanners_v2": {"virustotal": {"status": "clean"}}}
        raise APIError("400 Bad Request", 400)

    def rf_scan(url):
        if url == "https://good.example.com":
            return {
                "id": "rf_good",
                "status": "reported",
                "tasks": {"rf_good-static1": {"status": "reported", "score": 0}},
            }
        if url == "https://partial.example.com":
            return {
                "id": "rf_partial",
                "status": "reported",
                "tasks": {"rf_partial-static1": {"status": "reported", "score": 7}},
            }
        raise APIError("400 Invalid URL", 400)

    mock_ha.scan_url.side_effect = ha_scan
    mock_rf.scan_url.side_effect = rf_scan

    with tempfile.TemporaryDirectory() as temp_dir:
        urls_file = Path(temp_dir) / "urls.txt"
        urls_file.write_text(
            "https://good.example.com\n"
            "https://partial.example.com\n"
            "https://good.example.com\n"
            "https://failed.example.com\n",
            encoding="utf-8",
        )
        results_path = Path(temp_dir) / "scan_results.csv"
        control_path = Path(temp_dir) / "urls_control.txt"

        processor = URLFileProcessor(
            scanners={"HybridAnalysis": mock_ha, "RecordedFuture": mock_rf},
            results_file=str(results_path),
        )
        processor.control_file = control_path
        processor.process_file(str(urls_file))

        # Control file cleaned up after run
        assert not control_path.exists()
        # Duplicate URL was only submitted once per scanner (3 unique URLs)
        assert mock_ha.scan_url.call_count == 3
        assert mock_rf.scan_url.call_count == 3

        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 3
            assert [r["url"] for r in rows] == [
                "https://good.example.com",
                "https://partial.example.com",
                "https://failed.example.com",
            ]

            assert rows[0]["scan_status"] == "completed"
            assert rows[0]["ha_virustotal"] == "clean"
            assert rows[0]["rf_static1"] == "reported"
            assert rows[0]["rf_static1_score"] == "0"
            assert rows[0]["errors"] == ""

            assert rows[1]["scan_status"] == "partial_failure"
            assert rows[1]["ha_virustotal"] == "Failed scan"
            assert rows[1]["rf_static1"] == "reported"
            assert rows[1]["rf_static1_score"] == "7"
            assert "HybridAnalysis: 400 Bad Request" in rows[1]["errors"]

            assert rows[2]["scan_status"] == "failed"
            assert rows[2]["ha_virustotal"] == "Failed scan"
            assert rows[2]["rf_static1"] == "Failed scan"
            assert rows[2]["rf_static1_score"] == "Failed scan"
            assert "HybridAnalysis: 400 Bad Request" in rows[2]["errors"]
            assert "RecordedFuture: 400 Invalid URL" in rows[2]["errors"]

            # All rows from the same batch share the same formatted America/Mexico_City timestamp
            batch_timestamps = {r["timestamp"] for r in rows}
            assert len(batch_timestamps) == 1
            batch_timestamp = next(iter(batch_timestamps))
            assert re.fullmatch(r"\d{2}/\d{2}/\d{2} \d{2}:\d{2}", batch_timestamp)
            for row in rows:
                expected_ts = datetime.fromtimestamp(
                    int(row["generated_at"]),
                    settings.TIMEZONE,
                ).strftime(settings.TIMESTAMP_FORMAT)
                assert row["timestamp"] == expected_ts


def test_generate_results_writes_formatted_mexico_city_timestamp():
    """Verify timestamp uses DD/MM/YY HH:MM in America/Mexico_City and aligns with generated_at."""
    # 2026-12-30 01:49:00 UTC == 2026-12-29 19:49:00 CST (America/Mexico_City, UTC-6)
    fixed_utc = datetime(2026, 12, 30, 1, 49, 0, tzinfo=pytz.UTC)
    mock_scanners = {
        "HybridAnalysis": MagicMock(),
        "RecordedFuture": MagicMock(),
    }
    mock_scanners["HybridAnalysis"].retrieve_scan_results.return_value = {
        "scanners_v2": {"virustotal": {"status": "clean"}}
    }
    mock_scanners["RecordedFuture"].retrieve_scan_results.return_value = {
        "tasks": {"rf1-static1": {"status": "reported", "score": 1}}
    }

    with tempfile.TemporaryDirectory() as temp_dir:
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.urls = ["https://first.example.com", "https://failed.example.com"]
        processor.control_urls = [
            ["HybridAnalysis", "https://first.example.com", "ha1", True],
            ["RecordedFuture", "https://first.example.com", "rf1", True],
            ["HybridAnalysis", "https://failed.example.com", "error", "400 Bad Request"],
            ["RecordedFuture", "https://failed.example.com", "error", "400 Invalid URL"],
        ]

        with patch("src.utils.url_file_processor.datetime") as mock_datetime:
            mock_datetime.now.side_effect = lambda tz=None: fixed_utc.astimezone(tz)
            processor._generate_results()

            mock_datetime.now.assert_called_once_with(settings.TIMEZONE)

        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            assert reader.fieldnames is not None
            assert reader.fieldnames[:4] == ["url", "generated_at", "timestamp", "scan_status"]
            rows = list(reader)
            assert len(rows) == 2
            for row in rows:
                assert row["timestamp"] == "29/12/26 19:49"
                assert row["generated_at"] == str(int(fixed_utc.timestamp()))


def test_write_results_preserves_existing_timestamp_on_subsequent_runs():
    """Verify existing rows keep their original formatted timestamp when a new run appends."""
    fixed_utc = datetime(2026, 12, 30, 1, 49, 0, tzinfo=pytz.UTC)
    mock_scanners = {"HybridAnalysis": MagicMock()}
    mock_scanners["HybridAnalysis"].retrieve_scan_results.return_value = {
        "scanners_v2": {"virustotal": {"status": "clean"}}
    }

    with tempfile.TemporaryDirectory() as temp_dir:
        results_path = Path(temp_dir) / "scan_results.csv"
        with open(results_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(
                f,
                fieldnames=["url", "generated_at", "timestamp", "scan_status", "ha_virustotal"],
            )
            writer.writeheader()
            writer.writerow({
                "url": "https://earlier.example.com",
                "generated_at": "1766931300",
                "timestamp": "28/12/26 08:15",
                "scan_status": "completed",
                "ha_virustotal": "clean",
            })

        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.urls = ["https://later.example.com"]
        processor.control_urls = [
            ["HybridAnalysis", "https://later.example.com", "ha2", True],
        ]

        with patch("src.utils.url_file_processor.datetime") as mock_datetime:
            mock_datetime.now.side_effect = lambda tz=None: fixed_utc.astimezone(tz)
            processor._generate_results()

        with open(results_path, 'r', newline='', encoding='utf-8') as f:
            rows = list(csv.DictReader(f))
            assert len(rows) == 2
            assert rows[0]["url"] == "https://earlier.example.com"
            assert rows[0]["timestamp"] == "28/12/26 08:15"
            assert rows[1]["url"] == "https://later.example.com"
            assert rows[1]["timestamp"] == "29/12/26 19:49"

