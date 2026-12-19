# Desktop replay source

The installed Mac viewer opens historical sessions, reconstructs order books, compares synchronized replays and saves views locally. This directory contains source and test fixtures. The generated viewer pages contain market data and stay outside version control.

| Directory | Responsibility |
| --- | --- |
| product25 | Session extraction, exploration and offline pages |
| product26 | Indexed replay, input checks and reference reader |
| product27 | Synchronized comparison |
| product28 | Development placement tools and reporting |
| product29 | Workspace persistence and navigation |
| product30 | Parallel native replay and compressed cache |
| product31 | Session performance panel |
| product34 | Final home screen, launcher, verification and recovery tools |

## Using the sources

For a data-free check from the repository root run `python3 -B desktop/product34/storage_test.py`. The website demo uses synthetic inputs.

On the original authorized installation run `python3 -B desktop/restore.py --check` to check the source against the installed files. Files ending in `.private-in` hold placeholders for installation-specific validation values. The matching bindings are kept in ignored `build/desktop-local.json`. Keep that file with the private installation. The bindings are required to preserve the original validation checks.

Running the same command without `--check` restores missing sources under `build/` and refuses conflicts. Run the launcher from the installed build directory as described in the [user guide](product34/README.md). A fresh checkout alone cannot reconstruct the private installation. It also needs the authorized indexes, generated pages, matching native programs and release metadata. Keep these materials and exported results off the remote.
