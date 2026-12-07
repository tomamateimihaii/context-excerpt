from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "context_excerpt.py"


class ContextExcerptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.root = self.directory / "fixture root"
        self.root.mkdir()

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data, encoding="utf-8", newline="\n")
        return path

    def cli(self, *args, root=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root or self.root), *args],
            capture_output=True,
        )

    def output(self, *args, root=None):
        result = self.cli(*args, root=root)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8"))
        return result.stdout.decode("utf-8")

    def test_bundled_example_includes_only_selected_lines(self):
        output = self.output(
            "--max-bytes", "2000", "greeting.py:1-3", "task.md:3-4", root=ROOT / "examples",
        )
        self.assertIn("greeting.py:1-3", output)
        self.assertIn('    return f"{greeting}, {name}!"', output)
        self.assertIn("task.md:3-4", output)
        self.assertIn("Check the punctuation", output)
        self.assertNotIn("__main__", output)
        self.assertNotIn("# Greeting task", output)

    def test_merges_and_sorts_ranges_with_normalized_paths(self):
        self.write("sub dir/notes.txt", "a\nb\nc\nd\nomitted\nf\n")
        self.write("alpha.txt", "see first\n")
        selections = (
            "sub dir\\notes.txt:6", "./sub dir/notes.txt:3-4", "sub dir/notes.txt:1-3",
            "sub dir/notes.txt:4", "alpha.txt:1",
        )
        output = self.output(*selections)
        self.assertEqual(output, self.output(*reversed(selections)))
        self.assertLess(output.index("alpha.txt:1"), output.index("sub dir/notes.txt:1-4"))
        self.assertIn("a\nb\nc\nd\n", output)
        self.assertIn("sub dir/notes.txt:6", output)
        self.assertNotIn("omitted", output)
        self.assertEqual(output.count("\n## "), 3)

    def test_adjacent_ranges_are_merged(self):
        self.write("source.txt", "one\ntwo\nthree\nfour")
        output = self.output("source.txt:3-4", "source.txt:1-2")
        self.assertEqual(output.count("\n## "), 1)
        self.assertIn("source.txt:1-4", output)
        self.assertIn("one\ntwo\nthree\nfour\n", output)

    def test_markdown_and_path_backticks_fit_inside_their_fences(self):
        self.write("notes``.md", "````markdown\n# literal\n````\n")
        output = self.output("notes``.md:1-3")
        self.assertIn("## ``` notes``.md:1-3 ```", output)
        self.assertIn("\n`````\n````markdown\n# literal\n````\n`````\n", output)

    def test_utf8_bytes_are_counted_including_markdown(self):
        self.write("notes.txt", "Café ☕\n")
        raw = self.cli("notes.txt:1").stdout
        self.assertIn("Café ☕".encode("utf-8"), raw)
        self.assertEqual(self.cli("--max-bytes", str(len(raw)), "notes.txt:1").stdout, raw)
        for limit in (1, len(raw) - 1):
            with self.subTest(limit=limit):
                result = self.cli("--max-bytes", str(limit), "notes.txt:1")
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"--max-bytes", result.stderr)

    def test_bom_crlf_and_unterminated_last_line(self):
        self.write("win.txt", b"\xef\xbb\xbfone\r\ntwo\r\nthree")
        output = self.output("win.txt:2-3")
        self.assertNotIn("\ufeff", output)
        self.assertNotIn("\r", output)
        self.assertIn("\ntwo\nthree\n", output)

    def test_invalid_ranges_and_paths_never_produce_a_partial_bundle(self):
        self.write("first.txt", "one\ntwo\n")
        for selection, message in [
            ("first.txt:0", "PATH:LINE"),
            ("first.txt:2-1", "end line before"),
            ("first.txt:2-3", "extends past"),
            ("../outside.txt:1", "inside the root"),
            (f"{self.root / 'first.txt'}:1", "inside the root"),
            ("absent.txt:1", "absent.txt"),
        ]:
            with self.subTest(selection=selection):
                result = self.cli("first.txt:1", selection)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(message, result.stderr.decode("utf-8"))

    def test_blocks_symlinks_to_files_outside_the_root(self):
        outside = self.directory / "outside.txt"
        outside.write_text("external fixture", encoding="utf-8")
        link = self.root / "linked.txt"
        try:
            link.symlink_to(outside)
        except OSError as error:
            self.skipTest(f"symbolic link creation is unavailable ({error})")
        result = self.cli("linked.txt:1")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"resolves outside the root", result.stderr)

    def test_reports_non_text_inputs(self):
        for sample in (b"binary\0text", b"\xfe\xff\x00\x01"):
            with self.subTest(sample=sample):
                self.write("binary.txt", sample)
                result = self.cli("binary.txt:1")
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
