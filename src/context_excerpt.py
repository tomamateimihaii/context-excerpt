"""Collect selected source lines into a bounded Markdown handoff."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from itertools import islice
from pathlib import Path, PurePosixPath
import re
import sys
from typing import TextIO


LINE_RANGE = re.compile(r"([1-9][0-9]*)(?:-([1-9][0-9]*))?")
UNSUPPORTED_PATH = re.compile(r'[<>:"|?*\x00-\x1f]')
BACKTICKS = re.compile(r"`+")
HEADING = "# Context excerpts\n"


class InputError(ValueError):
    pass


@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int

    def label(self) -> str:
        return str(self.start) if self.start == self.end else f"{self.start}-{self.end}"


def parse_selection(selection: str) -> tuple[str, Span]:
    name, separator, requested = selection.rpartition(":")
    match = LINE_RANGE.fullmatch(requested)
    if not separator or match is None:
        raise InputError(f"{selection!r} must use PATH:LINE or PATH:START-END")
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or not path.parts or ".." in path.parts or UNSUPPORTED_PATH.search(name):
        raise InputError(f"{name!r} must be a relative file path inside the root")
    first = int(match[1])
    last = first if match[2] is None else int(match[2])
    if last < first:
        raise InputError(f"{selection!r} has an end line before its start line")
    if last > sys.maxsize:
        raise InputError(f"{selection!r} has a line number that is too large")
    return path.as_posix(), Span(first, last)


def merge_spans(spans: list[Span]) -> list[Span]:
    merged = []
    for span in sorted(spans):
        if merged and span.start <= merged[-1].end + 1:
            previous = merged[-1]
            merged[-1] = Span(previous.start, max(previous.end, span.end))
        else:
            merged.append(span)
    return merged


def source_file(root: Path, name: str) -> Path:
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root):
        raise InputError(f"{name!r} resolves outside the root")
    if not path.is_file():
        raise InputError(f"{name!r} is not a regular file")
    return path


def read_span(
    stream: TextIO, span: Span, after: int, name: str, remaining: int | None,
) -> str:
    selected = []
    for line in islice(stream, span.start - after - 1, span.end - after):
        if "\0" in line:
            raise InputError(f"{name!r} contains a NUL in the selected text")
        if remaining is not None:
            remaining -= len(line.encode("utf-8"))
            if remaining < 0:
                raise InputError("selected text exceeds --max-bytes")
        selected.append(line)
    if len(selected) != span.end - span.start + 1:
        raise InputError(f"{name}:{span.label()} extends past the end of the file")
    return "".join(selected)


def fence(value: str, minimum: int) -> str:
    longest = max((len(run[0]) for run in BACKTICKS.finditer(value)), default=0)
    return "`" * max(minimum, longest + 1)


def format_excerpt(name: str, span: Span, text: str) -> str:
    reference = f"{name}:{span.label()}"
    inline = fence(reference, 1)
    block = fence(text, 3)
    if not text.endswith("\n"):
        text += "\n"
    return f"\n## {inline} {reference} {inline}\n\n{block}\n{text}{block}\n"


def make_bundle(root: Path, selections: list[str], limit: int | None) -> str:
    by_file = defaultdict(list)
    for selection in selections:
        name, span = parse_selection(selection)
        by_file[name].append(span)

    chunks = [HEADING]
    used = len(HEADING.encode("utf-8"))
    for name in sorted(by_file):
        path = source_file(root, name)
        after = 0
        with path.open(encoding="utf-8-sig") as stream:
            for span in merge_spans(by_file[name]):
                remaining = None if limit is None else limit - used
                contents = read_span(stream, span, after, name, remaining)
                chunk = format_excerpt(name, span, contents)
                used += len(chunk.encode("utf-8"))
                if limit is not None and used > limit:
                    raise InputError(f"Markdown bundle exceeds --max-bytes {limit}")
                chunks.append(chunk)
                after = span.end
    return "".join(chunks)


def positive_integer(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a positive integer") from error
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="context-excerpt", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."), help="base directory for file paths")
    parser.add_argument("--max-bytes", type=positive_integer, help="maximum UTF-8 bytes in the bundle")
    parser.add_argument("selections", nargs="+", metavar="PATH:LINES", help="one line or an inclusive range")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")

    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise InputError("root must be a directory")
        bundle = make_bundle(root, args.selections, args.max_bytes)
        sys.stdout.write(bundle)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"context-excerpt: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
