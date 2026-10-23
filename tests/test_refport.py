import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from refport.cli import main
from refport.core import (
    AuditError,
    Entry,
    _git,
    audit_entries,
    make_report,
    read_tree,
    to_sarif,
    utf16_units,
)


def rules(*names, target="portable", root=0):
    return {
        f.rule
        for f in audit_entries(
            [Entry(name) for name in names], target=target, checkout_root_units=root
        )
    }


class FilenameTests(unittest.TestCase):
    def test_safe_tree_and_shared_parents(self):
        self.assertEqual(rules("src/a.py", "src/b.py", "docs/说明.md"), set())

    def test_windows_reserved_with_extension_and_superscript(self):
        for name in ("NUL.txt", "aux", "CON.foo.bar", "com¹.csv", "LPT9", "nul .txt", "conin$"):
            with self.subTest(name=name):
                self.assertIn("windows-device", rules(name))
        self.assertNotIn("windows-device", rules("company.md", "lpt0", "console"))

    def test_invalid_characters_and_terminal_data(self):
        for name in ("a:b", "bad\\name", "a?b", "x\ny", "x\x1by"):
            self.assertIn("windows-character", rules(name))

    def test_trailing_and_metadata_names(self):
        self.assertIn("windows-trailing", rules("x. "))
        self.assertIn("git-metadata-name", rules(".GIT./config"))

    def test_parent_case_conflict_without_same_leaf(self):
        findings = audit_entries([Entry("Src/a.py"), Entry("src/b.py")])
        collisions = [f for f in findings if f.rule == "name-collision"]
        self.assertEqual((collisions[0].path, collisions[0].related), ("Src", ("src",)))

    def test_file_vs_directory_and_explicit_tree_mode(self):
        self.assertIn("file-directory-collision", rules("x", "X/a"))
        findings = audit_entries([Entry("src", "040000"), Entry("src/a")])
        self.assertEqual(findings, [])

    def test_unicode_canonical_equivalence(self):
        self.assertIn("name-collision", rules("é.txt", "e\u0301.txt"))
        self.assertNotIn("name-collision", rules("é.txt", "e\u0301.txt", target="windows"))

    def test_windows_trailing_alias(self):
        self.assertIn("name-collision", rules("file", "file."))

    def test_utf16_counts_surrogate_pairs(self):
        self.assertEqual(utf16_units("A😀"), 3)
        self.assertIn("windows-component-length", rules("😀" * 128))
        self.assertNotIn("windows-component-length", rules("😀" * 127))

    def test_path_budget_boundary(self):
        self.assertNotIn("windows-legacy-path", rules("a" * 10, root=248))
        self.assertIn("windows-legacy-path", rules("a" * 10, root=249))
        self.assertNotIn("windows-legacy-path", rules("a" * 300, target="macos", root=249))

    def test_non_utf8_and_multibyte_component(self):
        self.assertIn("non-utf8-name", rules("bad\udcff"))
        self.assertIn("utf8-component-length", rules("界" * 86))

    def test_profiles_and_unchecked_modes(self):
        self.assertNotIn("windows-device", rules("NUL", target="macos"))
        self.assertIn("macos-colon", rules("a:b", target="macos"))
        findings = audit_entries([Entry("link", "120000"), Entry("module", "160000")])
        self.assertEqual({f.rule for f in findings}, {"symlink-unchecked", "submodule-unchecked"})

    def test_bad_input_is_not_clean(self):
        for names in [("",), ("/a",), ("a/../x",), ("a", "a")]:
            with self.assertRaises(AuditError):
                rules(*names)
        with self.assertRaises(AuditError):
            rules("a", target="unknown")
        with self.assertRaises(AuditError):
            rules("a", root=-1)

    def test_no_cross_directory_false_positive(self):
        self.assertEqual(rules("one/a", "two/A"), set())


class GitIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "bare repo.git"
        subprocess.run(["git", "init", "--bare", "--quiet", str(self.repo)], check=True)

    def git(self, *args, data=None):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], input=data).strip()

    def tree(self, *paths):
        blob = self.git("hash-object", "-w", "--stdin", data=b"original data")
        data = b"".join(b"100644 blob " + blob + b"\t" + path + b"\0" for path in paths)
        return self.git("mktree", "-z", data=data).decode()

    def test_real_bare_tree_never_checked_out(self):
        tree = self.tree(b"NUL.txt", b"README.md", b"readme.md", b"bad\nname")
        report = make_report(self.repo, tree, "portable", 80)
        self.assertEqual(report["tree"], tree)
        self.assertTrue(
            {"windows-device", "windows-character", "name-collision"}
            <= {f["rule"] for f in report["findings"]}
        )
        self.assertFalse((self.repo / "NUL.txt").exists())

    def test_clean_cli_and_json_exit(self):
        tree = self.tree(b"safe.txt")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main([str(self.repo), "--ref", tree, "--format", "json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["finding_count"], 0)

    def test_text_and_sarif_are_escaped(self):
        tree = self.tree(b"bad\x1b[2J\nname", b"A", b"a")
        for output_format in ("text", "sarif"):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([str(self.repo), "--ref", tree, "--format", output_format])
            self.assertEqual(code, 1)
            self.assertNotIn("\x1b", output.getvalue())
            if output_format == "sarif":
                sarif = json.loads(output.getvalue())
                self.assertEqual(sarif["version"], "2.1.0")
                self.assertTrue(
                    any("relatedLocations" in result for result in sarif["runs"][0]["results"])
                )

    def test_missing_repo_and_invalid_ref_fail(self):
        for repo, ref in (
            (self.repo / "absent", "HEAD"),
            (self.repo, "--help"),
            (self.repo, "missing"),
        ):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(repo), "--ref=" + ref]), 2)

    def test_ambient_git_dir_cannot_redirect_target(self):
        tree = self.tree(b"safe")
        with patch.dict(os.environ, {"GIT_DIR": str(self.repo / "absent")}):
            oid, _ = read_tree(self.repo, tree)
        self.assertEqual(oid, tree)

    def test_empty_tree(self):
        tree = self.git("mktree", data=b"").decode()
        self.assertEqual(make_report(self.repo, tree, "portable", 0)["entry_count"], 0)

    def test_invalid_utf8_tree(self):
        tree = self.tree(b"invalid\xff")
        self.assertIn(
            "non-utf8-name",
            {f["rule"] for f in make_report(self.repo, tree, "portable", 0)["findings"]},
        )


class OperationalTests(unittest.TestCase):
    def test_git_missing_timeout_and_size(self):
        for error in (FileNotFoundError(), OSError(), subprocess.TimeoutExpired("git", 30)):
            with (
                patch("refport.core.subprocess.run", side_effect=error),
                self.assertRaises(AuditError),
            ):
                _git(Path("."), "ls-tree")
        with (
            patch("refport.core.MAX_LISTING_BYTES", 1),
            patch(
                "refport.core.subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, b"long", b""),
            ),
            self.assertRaises(AuditError),
        ):
            _git(Path("."), "ls-tree")

    def test_malformed_listing_and_bounds(self):
        oid = b"a" * 40
        for outputs in ([b"bad"], [oid, b"malformed\0"]):
            with patch("refport.core._git", side_effect=outputs), self.assertRaises(AuditError):
                read_tree(Path("."))
        record = b"100644 blob " + oid + b"\tsafe\0"
        with (
            patch("refport.core._git", side_effect=[oid, record]),
            patch("refport.core.MAX_ENTRIES", 0),
            self.assertRaises(AuditError),
        ):
            read_tree(Path("."))

    def test_empty_sarif(self):
        self.assertEqual(to_sarif({"findings": []})["runs"][0]["results"], [])


if __name__ == "__main__":
    unittest.main()
