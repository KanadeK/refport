# Validation record — 0.1.0

Local release gates were actually run on Windows with Python 3.13.16 on 2026-10-23:

- 24 unittest tests passed, including real bare-Git-object integration and CLI exit/output checks.
- Statement coverage: 98.88% (179 statements; two module-launcher lines not measured by the in-process test run).
- Ruff lint and formatting checks passed.
- Wheel and source distribution built with pinned development tools.
- A fresh virtual environment outside the checkout installed the wheel using `--no-index --no-deps`; installed CLI help/version and the real Git-object demo passed; uninstall succeeded.
- Publishable source scan found no token/private-key patterns or machine-specific workspace paths. Pattern scanning is a limited check, not a proof that arbitrary private text cannot exist.
- Runtime dependency metadata is empty, and the distribution declares MIT. No third-party source or binary is bundled.

An independent review pass revisited the original use case, Git argument handling, immutable-tree resolution, prefix collisions, invalid byte names, terminal escaping, Unicode/length boundaries, memory limits and all README claims. Findings from the first lint pass were fixed before these gates. The memory limit is documented as a post-capture limit, avoiding an unsupported bounded-memory claim.

The GitHub Actions workflow runs the same checks on Linux, macOS and Windows with Python 3.11 and 3.13. Actual remote status is linked from the README badge; the matrix configuration alone is not a test result. There is no guarantee that all filesystems accept a tree that passes these conservative checks.
