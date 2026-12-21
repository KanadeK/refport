# RefPort

[![CI](https://github.com/KanadeK/refport/actions/workflows/ci.yml/badge.svg)](https://github.com/KanadeK/refport/actions/workflows/ci.yml)
[简体中文](README.zh-CN.md) · [MITNC-1.0](LICENSE)

Find Git tree names that can break a Windows or macOS checkout **before creating the worktree**. RefPort reads Git objects, so it works on a bare clone even when the same commit cannot be checked out on your machine.

```console
git clone --bare https://github.com/OWNER/REPOSITORY.git repository.git
refport repository.git --ref HEAD --target portable --format json
```

Useful for release maintainers and cross-platform CI: catch reserved device names, directory case aliases, Unicode collisions and checkout-root length problems while reviewing the commit that introduced them.

## Install and remove

Python 3.11+ and Git 2.30+ on PATH are required. There are no runtime Python dependencies and no network calls from RefPort. From this repository:

```console
python -m venv .venv
# Activate .venv for your shell, then:
python -m pip install .
refport --version
```

On PowerShell activate with `.venv\Scripts\Activate.ps1`; on POSIX shells use `. .venv/bin/activate`. Alternatively install the wheel downloaded from [Releases](https://github.com/KanadeK/refport/releases): `python -m pip install refport-0.1.0-py3-none-any.whl`. This project is not claimed to be published on PyPI. Source installation may download setuptools for the build.

Remove with `python -m pip uninstall refport`. Deactivate and remove your virtual environment if no longer needed. RefPort creates no cache, worktree, configuration file, or report file; shell redirection creates any report you request. A bare clone created by you can be removed separately.

## Run

```console
refport .
refport . --ref release-candidate --target windows
refport repository.git --ref HEAD --checkout-root-units 90 --format json
refport repository.git --ref HEAD --format sarif > portability.sarif
python -m refport . --ref HEAD
```

`--ref` accepts a commit, tag, or tree object and defaults to `HEAD`. It resolves once to an immutable tree ID. Only committed objects are scanned; uncommitted files and the index are outside the scan. Submodule **names** are checked but their content is not scanned. Symlink names are checked but targets and Windows privileges are not checked. Both produce explicit findings.

`--checkout-root-units N` is the length of a **future absolute checkout directory**, excluding its final separator, in UTF-16 code units. For example an emoji uses two units. The Windows/portable profile warns when `root + separator + relative path` is 260 units or more. `0` disables this advisory. This models legacy Win32 budgets; long-path-enabled applications differ.

| Exit | Meaning |
|---|---|
| 0 | No implemented findings |
| 1 | Findings, including uninspected symlinks/submodules |
| 2 | Invalid input, Git/timeout/size error, or output failure |

JSON has `schema_version`, resolved `tree`, selected `target`, root budget, entry/finding counts and `findings`. Each finding contains `rule`, `path`, `message`, and related spellings. SARIF 2.1.0 can be consumed by code-scanning tools; the CLI does not upload it. Text and JSON escape control characters in filenames.

## Checks and boundaries

| Profile | Rules |
|---|---|
| windows | Forbidden characters, trailing dot/space, device basenames including superscript COM/LPT digits, component UTF-16 budget, optional legacy full-path budget; conservative casefold/trailing-character collisions |
| macos | Conservative NFD/casefold collisions, colon advisory, decomposed UTF-8 component budget |
| portable (default) | Both profiles |

All profiles check Git metadata-name aliases, parent-directory aliases and file/directory prefix conflicts. Unicode casefold and NFD are conservative heuristics, **not exact NTFS/APFS/HFS+ emulation**; some reported pairs coexist on particular filesystems. The 255-byte decomposed-component budget is also conservative. No finding is a compatibility guarantee. Git's platform-specific short-name aliases and every `.git` obfuscation are not modeled. This is a filename audit, not a malicious-repository security scanner.

No blob contents are opened. Git hooks, checkout filters and project scripts are not run. Git itself must still be trusted and updated. Git reads have a 30-second timeout each. The listing is captured in memory before its 64 MiB limit is checked; the parsed tree is limited to 200,000 entries. Very large trees can therefore consume significant memory before rejection. Reports contain filenames; review those before sharing.

## Reproducible demo and development

```console
python examples/demo.py
```

The demo constructs actual Git objects with `NUL.txt` and case-colliding names in a temporary bare repository, audits them, asserts the findings and cleans up. It creates no impossible Windows filenames and requires no remote repository. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full lint/test/build commands and [design](docs/design.md) for acceptance criteria and alternatives.

## Why another checker?

[pathvalidate](https://github.com/thombashi/pathvalidate) validates individual strings; [pre-commit-hooks](https://github.com/pre-commit/pre-commit-hooks) has a useful case-conflict check. [portable-path-audit](https://github.com/7364588/portable-path-audit) and [repo-portability](https://github.com/maomao-1937/repo-portability) already cover many filename rules. RefPort focuses on an arbitrary **object tree in a bare repository**, explicit UTF-16 root budgeting and SARIF. Prefer those alternatives if their workflow already meets your needs.
