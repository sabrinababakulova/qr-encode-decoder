import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from qrstream import benchmark, video
from qrstream.__main__ import main


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "sample.pdf"
        self.data = b"%PDF-" + bytes(range(180)) * 5  # Seven packets
        self.source.write_bytes(self.data)

    def test_matrix_and_protected_output(self):
        output = self.source.with_suffix(".csv")
        args = ["qrstream", "benchmark", str(self.source), "--grid", "2x2",
                "--version", "5", "10", "--fps", "24", "30",
                "--workers", "1", "2", "-o", str(output)]
        with patch("sys.argv", args):
            main()
            with patch("sys.stderr", new_callable=StringIO), self.assertRaises(SystemExit):
                main()
        with output.open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["status"] for r in rows].count("invalid"), 2)
        valid = [r for r in rows if r["status"] == "verified"]
        self.assertEqual([(r["fps"], r["workers"]) for r in valid],
                         [("24", "1"), ("24", "2"), ("30", "1"), ("30", "2")])
        for row in valid:
            self.assertEqual(row["missing_packets"], "0")
            self.assertEqual(row["total_packets"], "7")
            self.assertAlmostEqual(float(row["playback_s"]), 2 / int(row["fps"]), places=6)
            self.assertEqual(float(row["useful_Bps"]), 905 * int(row["fps"]) / 2)
            self.assertGreater(float(row["decode_s"]), 0)
            self.assertGreater(float(row["cpu_pct"]), 0)

    def test_loss_and_recovery_across_passes(self):
        config = video.Settings(grid="2x2", fps=20)
        for limit, status, missing, seconds in [(1, "incomplete", 4, 0.1), (2, "verified", 0, 0.15)]:
            with self.subTest(loops=limit):
                # Seed 1 drops frame zero only. The first grid on pass two completes the PDF.
                output = StringIO()
                benchmark.run(self.data, self.source.name, output, [config], [1, 2], loops=limit,
                              drop_rate=0.5, seed=1)
                rows = list(csv.DictReader(StringIO(output.getvalue())))
                self.assertEqual(len(rows), 2)
                for row in rows:
                    self.assertEqual(row["status"], status)
                    self.assertEqual(row["first_pass_missing"], "4")
                    self.assertEqual(int(row["missing_packets"]), missing)
                    self.assertEqual(row["dropped_frames"], "1")
                    self.assertEqual(int(row["loops"]), limit)
                    self.assertEqual(float(row["playback_s"]), seconds)

    def test_complete_loss(self):
        output = StringIO()
        config = video.Settings(grid="4x3", fps=10, hold=3)
        count = benchmark.run(self.data, self.source.name, output, [config], [1], drop_rate=1)
        self.assertEqual(count, 0)
        row = next(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(row["missing_packets"], "7")
        self.assertEqual(row["dropped_frames"], "3")
        self.assertEqual(row["useful_Bps"], "0.0")
        self.assertEqual(row["status"], "incomplete")

    def test_bad_arguments_leave_no_csv(self):
        output = self.source.with_suffix(".csv")
        for option, value in [("--workers", "0"), ("--loops", "-1"), ("--drop-rate", "1.1")]:
            args = ["qrstream", "benchmark", str(self.source), "-o", str(output), option, value]
            with self.subTest(option=option), patch("sys.argv", args), patch("sys.stderr", StringIO()):
                with self.assertRaises(SystemExit):
                    main()
                self.assertFalse(output.exists())
