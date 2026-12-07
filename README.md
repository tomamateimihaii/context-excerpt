# Context Excerpt

Give an agent the exact source lines needed for a review or handoff. Context Excerpt combines selected ranges into one Markdown document and labels each block with its relative path and line numbers. Overlapping and adjacent ranges in the same file are merged.

## Try it

Run the bundled example from a checkout with Python 3.11 or later.

```sh
python src/context_excerpt.py --root examples --max-bytes 2000 greeting.py:1-3 task.md:3-4
```

Install the `context-excerpt` command with `python -m pip install .`. The output is UTF-8 Markdown on standard output and can be copied into an agent prompt or review.

## Select a range

- Use `path:7` for one line and `path:7-15` for an inclusive range. Line numbers start at one.
- Pass paths relative to `--root`. The current directory is the default root. Quote selections that contain spaces.
- The tool accepts UTF-8 text files, sorts blocks by relative path and starting line, and normalizes line endings to LF.
- Code fences grow to contain the selected text even when the file itself includes Markdown fences. [CommonMark fenced code blocks](https://spec.commonmark.org/0.31.2/#fenced-code-blocks)

`--max-bytes` measures the complete UTF-8 Markdown output, including headings and fences. A valid bundle is printed with exit code `0`. Invalid paths, ranges beyond the end of a file, and bundles that exceed the cap produce exit code `2` and an error on standard error.

## Develop

```sh
python -m unittest discover -s tests -v
```
