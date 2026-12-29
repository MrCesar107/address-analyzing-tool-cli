"""Tests for URLFileProcessor using real file operations."""
import pytest
import tempfile
import os
import csv
from unittest.mock import MagicMock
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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
        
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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
        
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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
        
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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
        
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
        processor.control_file = os.path.join(temp_dir, "urls_control.txt")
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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
        processor.control_file = control_file_path
        processor._create_new_control_file()

        assert processor.control_urls == []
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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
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
    from pathlib import Path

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
            assert "ha_crowdstrike_ml" in reader.fieldnames
            assert "rf_static1" in reader.fieldnames
            rows = list(reader)
            assert len(rows) == 2
            assert rows[0]["ha_crowdstrike_ml"] == "No results"
            assert rows[1]["ha_crowdstrike_ml"] == "no-result"


def test_generate_results_empty_does_not_crash():
    """Verify _generate_results returns cleanly when no scans succeeded."""
    from pathlib import Path

    mock_scanners = {"HybridAnalysis": MagicMock()}
    with tempfile.TemporaryDirectory() as temp_dir:
        results_path = Path(temp_dir) / "scan_results.csv"
        processor = URLFileProcessor(scanners=mock_scanners, results_file=str(results_path))
        processor.control_urls = [
            ["HybridAnalysis", "https://bad.example.com", "error", "400 Bad Request"]
        ]

        processor._generate_results()
        assert not results_path.exists()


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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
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
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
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
    from pathlib import Path

    mock_scanners = {"RecordedFuture": MagicMock()}
    mock_scanners["RecordedFuture"].retrieve_scan_results.return_value = {
        "status": "reported",
        "completed": "2026-01-01T00:00:00Z",
        "tasks": {"rf1-static1": {"status": "reported", "score": 0}},
    }

    with tempfile.TemporaryDirectory() as temp_dir:
        control_file_path = os.path.join(temp_dir, "urls_control.txt")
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

