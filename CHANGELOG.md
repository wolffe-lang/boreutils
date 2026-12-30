# Changelog

## Unreleased

- `csplit` removes its output pieces when interrupted, unless `-k` was given. It leaves inherited ignored signals alone. `bore csplit` uses the separate program beside `bore` (#178).
- `timeout` preserves signals it inherited as ignored, so closing a terminal no longer ends work started under `nohup timeout`. Default signals still reach the command, and its deadline still applies (#177).

## 0.1.3 — 2026-12-30

- On macOS 15.5, a trailing slash on a symbolic link to a file could make an operation affect the file instead of refusing. `rm`, `unlink`, `mv`, `cp`, `install`, `shred`, `truncate`, `ln`, `link`, and `touch` now reject the unsafe forms before they change the target (#172, #173).
- `mv l/ out` and `mv --strip-trailing-slashes l/ out` refuse when `l` points to a directory. This leaves both the link and directory intact, including on macOS 26, where GNU 9.11 moves the directory and leaves the link dangling (#173). Moving an ordinary file into a target directory named through a link still works.
- Release archives carry `THIRD-PARTY-NOTICES` for the runtime and Unicode data they include.

## 0.1.2 — 2026-12-18

- `sha224sum` and `sha256sum` feed whole blocks directly from the input chunk and use 32-bit SHA-2 rounds. Digests and command-line behavior are unchanged. In the Linux comparison on an approximately 100 MiB input, `sha256sum` took about 0.49 times its previous child CPU, both standalone and through `bore`.
- `cp -r` releases temporary paths and metadata as it walks each directory, and reuses two buffers when sorting entries by inode. It still uses the same entry order and preserves the same file metadata. On the 10,000-entry macOS test tree, standalone peak RSS was 76% lower, with similar child CPU.
- `tools/difftest` reads a kept scratch tree twice, a clock tick apart, before the first side runs. A read then moves no access time between the two sides on a file system mounted `relatime`, where a read in the tick of the tree's last status change used to leave one to move later, so `stat` printed a different `Access:` line for each side. Where a third read still moves an access time, as under `strictatime`, it refuses the scratch root by name (#120). The `cp -ub` case with a link as its source sets its files' times, so `-u` copies at any clock (#119).
- `du` and `ls` read a block size with GNU's whole grammar, through one parser they share. A leading `'` groups thousands; `human-readable` and `si` may be abbreviated; a unit alone (`K`, `MB`, `KiB`) is shown after each figure, one with a `D` by its letter alone (`KD` shows `K`); a count may be octal (`010`) or hexadecimal (`0x10`); a size may be as large as 2^64 − 1. Spellings GNU refuses are now refused: `b`, `1b`, `R` and a size past the largest are no longer taken. A refusal names its kind as GNU's does: an invalid argument, an invalid suffix, or an argument too large. `du` takes its block size from the first of `DU_BLOCK_SIZE`, `BLOCK_SIZE` and `BLOCKSIZE` that is set, read as GNU reads one: bytes `-B` would refuse as a suffix are dropped (`2x` is 2), a size past the largest is the largest, and a value with no number and no unit leaves the default, which is 512 when `POSIXLY_CORRECT` is set at all.
- `df` is written, the last of the 104 units: the listing and FILE operands, every option of GNU's manual (`-a`, `-B`, `-h`, `-H`, `-i`, `-k`, `-l`, `--output`, `-P`, `--total`, `-t`, `-T`, `-x`, `--sync`, `--no-sync`, `-v`), and `DF_BLOCK_SIZE`, `BLOCK_SIZE`, `BLOCKSIZE` and `POSIXLY_CORRECT`. The figures come from wolf-std's `fs.statfs`. With no call that lists the mounts (wolf-lang#1331), the table is `/proc/self/mountinfo` on Linux, and on macOS the lines `/sbin/mount` prints, read strictly: a line that does not read refuses the table. PAX takes the Linux path, but `df` has not been run there yet (#128). A name in the table that is not UTF-8 refuses it as well (wolf-lang#687). `--sync` reads the figures without a `sync(2)`, which wolf does not have. `bore` carries `df`.
- `tools/dftest` holds `df` to GNU 9.11 where the figures cannot move. On Linux each layout is a mount table a privileged container made; on macOS the cases run on read-only disk images. The gauntlet runs it and its selftest on both hosts.
- `stat -f` is still refused, now as not written yet: the file-system record exists since wolf 0.2.43.

## 0.1.1 — 2026-12-04

- Correct the release gate so a planned skipped job cannot prevent the final verification from passing its tested commit to the release workflow.
- Keep failures and cancellations of the informational field job out of the tier verdict.
- Version 0.1.0 was tagged but not published.

## 0.1.0 — 2026-12-03

- First 0.1.0 release of the implemented core utilities. Existing per-utility compatibility boundaries and named refusals remain; this is not a claim of complete GNU coreutils parity.
- Align the package manifest with the existing shared 0.1.0 CLI version. Every version-capable archived utility is checked for that version. POSIX `test` keeps its operand grammar, and `false` exits 1 after printing its version as GNU's does; the release check names both explicitly.
- Require the full matrix with every suite at the exact tag before staging macOS arm64 and Linux x86-64 archives with SHA-256 sidecars as a draft. The release workflow uses the shared release infrastructure at `183a4e18`, whose smoke job can read the draft it staged.
- The archives carry `LICENSE` (GPL-3.0-or-later). The wolf Training Data Permission in `LICENSE-TRAINING-DATA` covers this repository's text and is not in the archives.
- `users`, `who`, `pinky` and `uptime` read the x86-64 utmp layout on PAX as well as on Linux. On PAX, `uptime` names a missing `/proc/uptime` or `/proc/loadavg` and exits 1 instead of reporting invented values.
- `sort`: a plain byte-order sort of 4,096 lines or more compares cached eight-byte key prefixes first. On a million-line input it used about 17 % less CPU than before, with peak memory inside its bound. It stays single-threaded.
- Pin wolf 0.2.43 and lupin 0.1.63; the archives are built with them. The CI runners are pinned to ubuntu-24.04.
- `bore`: the utilities in one program, chosen by the name it is run under, or `bore NAME ARG...`; `dd`, `shred`, `sleep`, `sync`, `tail` and `timeout` stay separate programs and `bore NAME` runs the one beside it. Experimental: built and tested in CI, not in the release archives or the packages.
- The utilities' code moves into modules under `src/cmd/`, each `src/NAME.lu` a short entry; no utility's behaviour changes.
- `tools/multicalltest` holds `bore` to the separate programs (census, refusals, signal dispositions, size in loadable bytes, the PAX page bound, start-up, no signal hub or thread path, the six beside it); the gauntlet runs it and the corpus through `bore` by link and by name, and a `links` job runs the kill, identity, root and in-out tests through its links.
- `tools/fetch-toolchain` tries a refused download three more times, five seconds apart; the pinned digests still decide what is accepted.
- Known differences from GNU are listed in the README's "Differences from GNU". Open ones include `stty rows` and `cols`, which are refused (#74), and macOS-only differences in `dir` and `vdir` owner names, `numfmt`, `od`, `printf` and `tee` (#58, #59, #60, #91, #92).
