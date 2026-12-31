"""python -m unittest tests.test_security   (which versions the security rebuild picks)"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".github", "security"))
import fixes


def found(*rows):
    return fixes.findings({"matches": [{"artifact": {"type": kind, "name": name, "version": version}, "vulnerability": {"id": cve, "fix": {"state": "fixed" if fix else "not-fixed", "versions": list(fix)}}} for kind, name, version, cve, *fix in rows]})


OLD = [("python", "pillow", "11.3.0", "CVE-1", "12.1.1"), ("python", "Pillow", "11.3.0", "CVE-2", "13.0.0"), ("python", "typing-extensions", "4.9.0", "CVE-3", "4.10.0", "5.0.0"),
       ("python", "aiohttp", "3.14.5", "CVE-4", "3.13.9", "3.15.0rc1"), ("python", "yarl", "1.25.1", "CVE-5"), ("deb", "openssl", "3.5.1-1", "CVE-7", "3.5.1-2")]


class Fixes(unittest.TestCase):
    def test_the_lowest_version_that_fixes_everything(self):
        """No downgrade, no version before its release, and packages without a fix stay."""
        self.assertEqual(fixes.bump(found(*OLD), "# ours\naiohttp==3.14.5\nPillow==11.3.0\ntyping_extensions==4.9.0\nyarl==1.25.1\n"),
                         "# ours\naiohttp==3.14.5\nPillow==13.0.0\ntyping_extensions==4.10.0\nyarl==1.25.1\n")

    def test_only_a_rebuild_that_fixes_something_counts(self):
        self.assertEqual(fixes.compare(found(*OLD), found(*OLD)), [])
        self.assertEqual(fixes.compare(found(*OLD), found(*OLD[:-1])), ["openssl 3.5.1-1: CVE-7"])
