import gzip
import io
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import triage


def log_line(timestamp: datetime, status: str = "499") -> str:
    return (
        f'127.0.0.1 - - [{timestamp:%d/%b/%Y:%H:%M:%S %z}] '
        f'"GET /login HTTP/1.1" {status} 123'
    )


class TriageTests(unittest.TestCase):
    def test_cli_reads_plain_and_gzip_logs(self) -> None:
        line = log_line(datetime.now(timezone.utc) - timedelta(minutes=1))
        with TemporaryDirectory() as directory:
            for name in ("access.log", "access.log.gz"):
                with self.subTest(name=name):
                    path = Path(directory) / name
                    if path.suffix == ".gz":
                        with gzip.open(path, "wt", encoding="utf-8") as stream:
                            stream.write(line + "\n")
                    else:
                        path.write_text(line + "\n", encoding="utf-8")
                    output = io.StringIO()
                    with patch("sys.argv", [
                        "triage.py", "--file", str(path), "--minutes", "15",
                        "--status", "499,321", "--top", "10",
                    ]), redirect_stdout(output):
                        triage.main()
                    self.assertIn("| 1 | 499 | /login | 1 |", output.getvalue())

    def test_window_boundaries_and_status_filter(self) -> None:
        now = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
        lines = [
            log_line(now - timedelta(minutes=15)),
            log_line(now),
            log_line(now - timedelta(minutes=15, seconds=1)),
            log_line(now + timedelta(seconds=1)),
            log_line(now, "200"),
            "malformed",
        ]
        with patch.object(triage, "datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            counts = triage.triage(lines, 15, {499, 321})
        self.assertEqual(counts, {(499, "/login"): 2})

    def test_parser_rejects_long_status_codes(self) -> None:
        now = datetime.now(timezone.utc)
        self.assertIsNone(triage.parse_line(log_line(now, "4999")))

    def test_invalid_cli_arguments_report_usage_errors(self) -> None:
        cases = [
            ["--minutes", "0"], ["--minutes", "-1"],
            ["--top", "0"], ["--top", "-1"],
            ["--status", "499,nope"], ["--status", ""],
            ["--status", "499,"],
            ["--minutes", "999999999999999999999999"],
            ["--minutes", "9999999999"],
        ]
        for arguments in cases:
            with self.subTest(arguments=arguments):
                error = io.StringIO()
                with patch("sys.argv", [
                    "triage.py", "--file", "unused.log", *arguments,
                ]), redirect_stderr(error), self.assertRaises(SystemExit) as caught:
                    triage.main()
                self.assertEqual(caught.exception.code, 2)
                self.assertIn("error:", error.getvalue())

    def test_no_matches_exits_with_one(self) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "empty.log"
            path.write_text("", encoding="utf-8")
            error = io.StringIO()
            with patch("sys.argv", [
                "triage.py", "--file", str(path),
            ]), redirect_stderr(error), self.assertRaises(SystemExit) as caught:
                triage.main()
            self.assertEqual(caught.exception.code, 1)
            self.assertIn("No matching entries found", error.getvalue())

    def test_parser_accepts_extension_methods(self) -> None:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        for method in ("TRACE", "CONNECT", "PROPFIND", "CUSTOM!METHOD"):
            with self.subTest(method=method):
                line = log_line(now).replace("GET", method)
                self.assertEqual(triage.parse_line(line), (now, 499, "/login"))

    def test_render_escapes_pipe_in_path(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            triage.render(triage.Counter({(499, "/a|b"): 2}), 10)
        self.assertIn("| 1 | 499 | /a&#124;b | 2 |", output.getvalue())

    def test_file_errors_are_reported_without_tracebacks(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "invalid.log").write_bytes(b"\xff")
            (root / "invalid.log.gz").write_bytes(b"not gzip")
            (root / "truncated.log.gz").write_bytes(
                gzip.compress(b"some log data")[:-5]
            )
            compressed = bytearray(gzip.compress(b"some log data"))
            compressed[10] = 7
            (root / "corrupt.log.gz").write_bytes(compressed)
            for name in (
                "missing.log", "invalid.log", "invalid.log.gz", "truncated.log.gz",
                "corrupt.log.gz",
            ):
                with self.subTest(name=name):
                    error = io.StringIO()
                    with patch("sys.argv", [
                        "triage.py", "--file", str(root / name),
                    ]), redirect_stderr(error), self.assertRaises(SystemExit) as caught:
                        triage.main()
                    self.assertEqual(caught.exception.code, 2)
                    self.assertIn("error reading", error.getvalue())
                    self.assertNotIn("Traceback", error.getvalue())


if __name__ == "__main__":
    unittest.main()
