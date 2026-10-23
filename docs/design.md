# Design and release acceptance

User: a maintainer validating a commit before publishing or a contributor unable to check it out. Complete flow: bare clone → choose ref → read tree → inspect actionable paths → fail CI when findings exist.

Architecture: Git resolves a commit/tag/tree once, then `ls-tree -r -t -z --full-tree` supplies modes and raw filename bytes. No blobs, checkout, hooks or filters are needed. Parsing uses surrogateescape to report invalid UTF-8. A pure rule engine inspects components and indexes normalized prefixes; renderers produce escaped text, JSON or SARIF. Git is invoked using argv, never a shell; user refs are passed after `--end-of-options`, then only the validated object ID is used for listing. Ambient Git directory overrides are removed for these reads.

Acceptance: actual bare trees with invalid Windows names and case collisions must be detected on Windows; a clean tree exits 0; findings exit 1; unknown ref and operational failures exit 2. Verify parent alias conflicts, UTF-16 surrogate pairs, 259/260 boundary, invalid UTF-8, symlinks and gitlinks. The tool must not materialize invalid names or leak raw terminal control characters. The example must create and inspect real Git objects. Packaging must work in a fresh virtual environment outside the source directory.

Demand and overlap were reviewed on 2026-10-23: [checkout #219](https://github.com/actions/checkout/issues/219), [prflow #1196](https://github.com/The01Geek/prflow/issues/1196), [SWE-agent #1518](https://github.com/SWE-agent/SWE-agent/issues/1518). The closest alternatives are linked in the README. Rules themselves are not new; bare-tree input and explicit root units form the product boundary. Platform rules follow [Microsoft naming documentation](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file); Git input follows [ls-tree](https://git-scm.com/docs/git-ls-tree). No third-party implementation was copied.

Deferred: exact filesystem equivalence, every Git metadata protection rule, blob/symlink target security, recursive submodule scans, automatic renaming, baseline suppression and network fetching. A failed/incomplete scan is never reported as clean.
