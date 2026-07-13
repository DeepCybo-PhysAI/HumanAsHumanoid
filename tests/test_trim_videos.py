import tempfile
import unittest
from pathlib import Path

from tools import trim_videos as tv


class TrimVideoHelperTests(unittest.TestCase):
    def test_discovers_task_folders_with_ego_and_exo_videos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = root / "mofang"
            task.mkdir()
            (task / "mofang_ego.mp4").write_bytes(b"ego")
            (task / "mofang_exo.mp4").write_bytes(b"exo")
            incomplete = root / "missing_exo"
            incomplete.mkdir()
            (incomplete / "missing_exo_ego.mp4").write_bytes(b"ego")

            pairs = tv.discover_pairs(root)

        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].task, "mofang")
        self.assertEqual(pairs[0].ego.name, "mofang_ego.mp4")
        self.assertEqual(pairs[0].exo.name, "mofang_exo.mp4")

    def test_discovers_pairs_by_directory_even_when_prefixes_differ(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = root / "daoshui"
            task.mkdir()
            (task / "daoshui_ego.mp4").write_bytes(b"ego")
            (task / "daoshi_exo.mp4").write_bytes(b"exo")

            pairs = tv.discover_pairs(root)

        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].ego.name, "daoshui_ego.mp4")
        self.assertEqual(pairs[0].exo.name, "daoshi_exo.mp4")

    def test_parse_time_accepts_seconds_and_colon_formats(self):
        self.assertEqual(tv.parse_time("12.5"), 12.5)
        self.assertEqual(tv.parse_time("01:02.5"), 62.5)
        self.assertEqual(tv.parse_time("01:02:03.25"), 3723.25)

    def test_parse_time_rejects_invalid_values(self):
        for raw in ("", "-1", "abc", "1:2:3:4"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    tv.parse_time(raw)

    def test_validate_range_rejects_bad_ranges(self):
        with self.assertRaises(ValueError):
            tv.validate_range(5.0, 5.0, 10.0)
        with self.assertRaises(ValueError):
            tv.validate_range(7.0, 6.0, 10.0)
        with self.assertRaises(ValueError):
            tv.validate_range(0.0, 11.0, 10.0)

    def test_validate_range_returns_clean_range(self):
        self.assertEqual(tv.validate_range(1.0, 3.5, 10.0), (1.0, 3.5))

    def test_trimmed_output_path_adds_trimmed_before_extension(self):
        source = Path("videos/mofang/mofang_ego.mp4")

        output = tv.trimmed_output_path(source)

        self.assertEqual(output, Path("videos/mofang/mofang_ego_trimmed.mp4"))

    def test_ensure_output_available_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "clip_trimmed.mp4"
            output.write_bytes(b"exists")

            with self.assertRaises(FileExistsError):
                tv.ensure_output_available(output)


class TrimVideoApiHelperTests(unittest.TestCase):
    def test_pair_to_payload_uses_video_urls_and_duration_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = root / "mofang"
            task.mkdir()
            ego = task / "mofang_ego.mp4"
            exo = task / "mofang_exo.mp4"
            ego.write_bytes(b"ego")
            exo.write_bytes(b"exo")
            pair = tv.VideoPair(task="mofang", ego=ego, exo=exo)

            payload = tv.pair_to_payload(pair, root, lambda path: 12.25 if path == ego else 10.0)

        self.assertEqual(payload["task"], "mofang")
        self.assertEqual(payload["ego"]["name"], "mofang_ego.mp4")
        self.assertEqual(payload["ego"]["url"], "/videos/mofang/mofang_ego.mp4")
        self.assertEqual(payload["ego"]["duration"], 12.25)
        self.assertEqual(payload["exo"]["url"], "/videos/mofang/mofang_exo.mp4")
        self.assertEqual(payload["exo"]["duration"], 10.0)

    def test_build_trim_jobs_parses_independent_ego_and_exo_ranges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = root / "mofang"
            task.mkdir()
            ego = task / "mofang_ego.mp4"
            exo = task / "mofang_exo.mp4"
            ego.write_bytes(b"ego")
            exo.write_bytes(b"exo")
            pair = tv.VideoPair(task="mofang", ego=ego, exo=exo)

            jobs = tv.build_trim_jobs(
                pair,
                {
                    "ego": {"start": "1.5", "end": "4"},
                    "exo": {"start": "00:02", "end": "00:05.5"},
                },
                {"ego": 10.0, "exo": 9.0},
            )

        self.assertEqual([job.label for job in jobs], ["ego", "exo"])
        self.assertEqual(jobs[0].source, ego)
        self.assertEqual(jobs[0].output, task / "mofang_ego_trimmed.mp4")
        self.assertEqual((jobs[0].start, jobs[0].end), (1.5, 4.0))
        self.assertEqual((jobs[1].start, jobs[1].end), (2.0, 5.5))

    def test_ffmpeg_trim_command_uses_argument_list_without_overwrite(self):
        job = tv.TrimJob(
            label="ego",
            source=Path("input ego.mp4"),
            output=Path("output ego.mp4"),
            start=1.25,
            end=3.5,
        )

        command = tv.ffmpeg_trim_command(job)

        self.assertEqual(command[0], "ffmpeg")
        self.assertIn("-n", command)
        self.assertIn("input ego.mp4", command)
        self.assertIn("output ego.mp4", command)
        self.assertNotIn("-y", command)


if __name__ == "__main__":
    unittest.main()
