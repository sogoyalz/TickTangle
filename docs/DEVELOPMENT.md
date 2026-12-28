# Development notes

Start with [Build and test](../README.md#build-and-test) in the README. This page covers source archives, native experiment checks, coverage and the historical viewer.

## Source archives

Use a Git checkout for development. For a full synthetic source archive run `git archive --format=tar HEAD -o ../ticktangle.tar` from a committed checkout, then extract into a fresh directory. Check that ARCHIVE_REVISION contains the expected 40-character commit ID. This label is for reproducibility, not authentication. Plain folder copies without Git metadata or an expanded revision cannot reproduce the study. The separately verified source pack uses its own manifest. Keep historical studies in a trusted checkout.

## Native experiment checks

Run `"$PYTHON" -B tools/qualify_native.py build/release build/native-attempt-01` with a fresh destination. It retains raw launches, hashes and diagnostics even if the synthetic checks fail. A successful exporter exit alone cannot qualify a comparison. A failed gate withholds the comparison. Never pool passing subsets or overwrite failed attempts. Hardware qualification and market cost validation require separate evidence.

## Coverage

For two independent instrumented builds run `tools/coverage_review.py BUILD RAW NEW_REPORT` with Python and matching LLVM tools for each, followed by `tools/coverage_repeat.py REPORT1 REPORT2`. Inspect the warnings in both reports. Matching counter geometry does not imply matching hits.

## Historical desktop replay

The [desktop viewer](../desktop/product34/README.md) supports synchronized session comparisons, saved views and local performance monitoring. The [installation guide](../desktop/README.md) covers building the native reader and installing version 1.0.5 on a prepared machine.

A fresh checkout includes the synthetic sessions. Historical replay also requires authorized local indexes, generated pages, matching release metadata and machine-specific settings. Keep these files and historical exports outside Git.
