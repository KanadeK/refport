"""Read a Git object tree and audit names without creating a worktree."""

from __future__ import annotations

import os
import re
import subprocess
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote_from_bytes

MAX_ENTRIES = 200_000
MAX_LISTING_BYTES = 64 * 1024 * 1024
FORBIDDEN = re.compile(r'[<>:"\\|?*\x00-\x1f]')
DEVICES = {"con", "prn", "aux", "nul", "clock$", "conin$", "conout$"} | {
    prefix + digit for prefix in ("com", "lpt") for digit in "123456789¹²³"
}


class AuditError(ValueError):
    """An audit could not be completed; do not interpret it as a clean tree."""


@dataclass(frozen=True)
class Entry:
    path: str
    mode: str = "100644"


@dataclass(frozen=True)
class Finding:
    rule: str
    path: str
    message: str
    related: tuple[str, ...] = ()


def _git(repo: Path, *args: str) -> bytes:
    env = os.environ.copy()
    # Explicit -C must not be redirected by ambient repository-selection variables.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(key, None)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        result = subprocess.run(  # noqa: S603 - argv only; no shell or executable from repository
            ["git", "-C", str(repo), *args],  # noqa: S607 - use the user's installed Git
            capture_output=True,
            env=env,
            timeout=30,
            check=False,
        )
    except FileNotFoundError as exc:
        raise AuditError("Git is required and was not found on PATH") from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AuditError("Git could not complete the read within 30 seconds") from exc
    if result.returncode:
        raise AuditError("Git could not read the repository or resolve the requested tree")
    if len(result.stdout) > MAX_LISTING_BYTES:
        raise AuditError("Git output exceeds the 64 MiB listing limit")
    return result.stdout


def read_tree(repo: Path, ref: str = "HEAD") -> tuple[str, list[Entry]]:
    """Resolve once, then inspect only the resolved tree, including directory entries."""
    raw_oid = _git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{tree}").strip()
    if not re.fullmatch(rb"[0-9a-f]{40}|[0-9a-f]{64}", raw_oid):
        raise AuditError("Git returned an invalid tree object ID")
    oid = raw_oid.decode("ascii")
    listing = _git(repo, "ls-tree", "-r", "-t", "-z", "--full-tree", oid)
    entries = []
    for record in listing.split(b"\0"):
        if not record:
            continue
        try:
            metadata, raw_path = record.split(b"\t", 1)
            mode, _kind, _object_id = metadata.split(b" ")
        except ValueError as exc:
            raise AuditError("Git returned a malformed tree listing") from exc
        entries.append(
            Entry(raw_path.decode("utf-8", errors="surrogateescape"), mode.decode("ascii"))
        )
        if len(entries) > MAX_ENTRIES:
            raise AuditError("Tree exceeds the 200,000 entry limit")
    return oid, entries


def utf16_units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _canonical(path: str, target: str) -> tuple[str, ...]:
    components = path.split("/")
    if target in ("windows", "portable"):
        components = [part.rstrip(" .") for part in components]
    if target in ("macos", "portable"):
        components = [unicodedata.normalize("NFD", part) for part in components]
    return tuple(part.casefold() for part in components)


def audit_entries(
    entries: list[Entry], *, target: str = "portable", checkout_root_units: int = 0
) -> list[Finding]:
    if target not in ("windows", "macos", "portable"):
        raise AuditError("Unknown target profile")
    if not 0 <= checkout_root_units <= 32767:
        raise AuditError("Checkout root budget must be between 0 and 32767 UTF-16 units")
    findings = []
    seen = set()
    aliases: dict[tuple[str, ...], set[str]] = {}
    leaves: dict[tuple[str, ...], set[str]] = {}
    for entry in entries:
        path = entry.path
        if (
            not isinstance(path, str)
            or not path
            or any(p in ("", ".", "..") for p in path.split("/"))
        ):
            raise AuditError("Invalid relative Git tree path")
        if path in seen:
            raise AuditError("Duplicate path in tree listing")
        seen.add(path)
        parts = path.split("/")
        try:
            path.encode("utf-8")
        except UnicodeEncodeError:
            findings.append(
                Finding("non-utf8-name", path, "Name cannot be represented as valid UTF-8")
            )
            continue
        # Include implicit prefixes too, so this API remains correct without -t listings.
        for index in range(1, len(parts) + 1):
            prefix = "/".join(parts[:index])
            aliases.setdefault(_canonical(prefix, target), set()).add(prefix)
        if entry.mode != "040000":
            leaves.setdefault(_canonical(path, target), set()).add(path)
        for part in parts:
            if target in ("windows", "portable"):
                if FORBIDDEN.search(part):
                    findings.append(
                        Finding(
                            "windows-character",
                            path,
                            "A component contains a Windows-forbidden character",
                        )
                    )
                if part.endswith((" ", ".")):
                    findings.append(
                        Finding(
                            "windows-trailing", path, "A component ends in an ASCII space or period"
                        )
                    )
                if part.split(".", 1)[0].rstrip(" ").casefold() in DEVICES:
                    findings.append(
                        Finding(
                            "windows-device",
                            path,
                            "A component uses a reserved Windows device basename",
                        )
                    )
                if utf16_units(part) > 255:
                    findings.append(
                        Finding(
                            "windows-component-length", path, "A component exceeds 255 UTF-16 units"
                        )
                    )
            if part.rstrip(" .").casefold() == ".git":
                findings.append(
                    Finding(
                        "git-metadata-name", path, "A component aliases Git's metadata directory"
                    )
                )
            if target in ("macos", "portable"):
                if ":" in part:
                    findings.append(
                        Finding(
                            "macos-colon",
                            path,
                            "A colon is not portable across macOS filename interfaces",
                        )
                    )
                if len(unicodedata.normalize("NFD", part).encode("utf-8")) > 255:
                    findings.append(
                        Finding(
                            "utf8-component-length",
                            path,
                            "A decomposed component exceeds the conservative 255-byte budget",
                        )
                    )
        if target in ("windows", "portable") and checkout_root_units:
            total = checkout_root_units + 1 + utf16_units(path)
            if total >= 260:
                findings.append(
                    Finding(
                        "windows-legacy-path",
                        path,
                        f"Root plus separator plus path uses {total} UTF-16 units; legacy budget is 259",
                    )
                )
        if entry.mode == "120000":
            findings.append(
                Finding(
                    "symlink-unchecked",
                    path,
                    "Symlink name checked; target and checkout privileges were not checked",
                )
            )
        elif entry.mode == "160000":
            findings.append(
                Finding(
                    "submodule-unchecked",
                    path,
                    "Submodule name checked; its referenced tree was not scanned",
                )
            )
    for spellings in aliases.values():
        if len(spellings) > 1:
            paths = sorted(spellings)
            findings.append(
                Finding(
                    "name-collision",
                    paths[0],
                    "Paths alias under the selected conservative case/Unicode profile",
                    tuple(paths[1:]),
                )
            )
    # Prefix occupancy is collected in linear path-prefix work, without an all-pairs scan.
    directories = set()
    for entry in entries:
        parts = entry.path.split("/")
        directories.update(_canonical("/".join(parts[:i]), target) for i in range(1, len(parts)))
        if entry.mode == "040000":
            directories.add(_canonical(entry.path, target))
    for key in sorted(leaves.keys() & directories):
        paths = sorted(aliases[key])
        findings.append(
            Finding(
                "file-directory-collision",
                paths[0],
                "A file or gitlink aliases a directory prefix",
                tuple(paths[1:]),
            )
        )
    # Repeated problematic parent components produce only one finding per path/rule.
    return sorted(set(findings), key=lambda finding: (finding.path, finding.rule, finding.related))


def make_report(repo: Path, ref: str, target: str, checkout_root_units: int) -> dict:
    oid, entries = read_tree(repo, ref)
    findings = audit_entries(entries, target=target, checkout_root_units=checkout_root_units)
    return {
        "schema_version": 1,
        "tree": oid,
        "target": target,
        "checkout_root_units": checkout_root_units,
        "entry_count": len(entries),
        "finding_count": len(findings),
        "findings": [asdict(finding) for finding in findings],
    }


def to_sarif(report: dict) -> dict:
    rules = sorted({finding["rule"] for finding in report["findings"]})
    results = []
    for finding in report["findings"]:
        locations = []
        for path in (finding["path"], *finding["related"]):
            uri = quote_from_bytes(path.encode("utf-8", "surrogateescape"), safe="/")
            locations.append(
                {"physicalLocation": {"artifactLocation": {"uri": uri, "uriBaseId": "%SRCROOT%"}}}
            )
        results.append(
            {
                "ruleId": finding["rule"],
                "level": "warning",
                "message": {"text": finding["message"]},
                "locations": locations[:1],
            }
        )
        if len(locations) > 1:
            results[-1]["relatedLocations"] = [
                {"id": i, **location} for i, location in enumerate(locations[1:], 1)
            ]
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "RefPort",
                        "version": "0.1.0",
                        "rules": [{"id": rule} for rule in rules],
                    }
                },
                "results": results,
            }
        ],
    }
