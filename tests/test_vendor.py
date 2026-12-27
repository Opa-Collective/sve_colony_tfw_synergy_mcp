import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from sve_runtime.cli import apply_vendor_patches
from sve_runtime.config import ConfigError

ROOT = Path(__file__).resolve().parent.parent


class VendorPatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.vendor = self.root / ".vendor/paperclip"
        self.vendor.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.vendor)], check=True)
        (self.vendor / "value.txt").write_text("before\n")
        patch_dir = self.root / "patches/paperclip"
        patch_dir.mkdir(parents=True)
        (patch_dir / "change.patch").write_text(
            "diff --git a/value.txt b/value.txt\n"
            "--- a/value.txt\n"
            "+++ b/value.txt\n"
            "@@ -1 +1 @@\n"
            "-before\n"
            "+after\n"
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_patch_is_idempotent(self):
        apply_vendor_patches(self.root, "paperclip", self.vendor)
        apply_vendor_patches(self.root, "paperclip", self.vendor)
        self.assertEqual((self.vendor / "value.txt").read_text(), "after\n")

    def test_patch_rejects_unknown_source(self):
        (self.vendor / "value.txt").write_text("other\n")
        with self.assertRaisesRegex(ConfigError, "change.patch"):
            apply_vendor_patches(self.root, "paperclip", self.vendor)

    def test_paperclip_quota_patch_matches_pinned_source(self):
        archive = self.root / "paperclip-source.tar"
        subprocess.run([
            "git", "-C", str(ROOT / ".vendor/paperclip"), "archive", "-o", str(archive), "HEAD",
            "server/src/__tests__/issue-recovery-actions.test.ts",
            "server/src/adapters/http/execute.test.ts",
            "server/src/adapters/http/execute.ts",
            "server/src/services/execution-recovery-resolution.ts",
            "server/src/services/legacy-execution-recovery.ts",
            "server/src/services/native-runtime/native-safe-replacement.test.ts",
        ], check=True)
        shutil.unpack_archive(archive, self.vendor)
        source = self.vendor / "packages/adapters/claude-local/src/server/quota.ts"
        source.parent.mkdir(parents=True)
        source.write_text(
            "function quoteForShell(value: string): string {\n"
            "  return `'${value.replace(/'/g, `'\\\\''`)}'`;\n"
            "}\n\n"
            "function buildClaudeCliShellProbeCommand(): string {\n"
            "  const feed = \"(sleep 2; printf '/usage\\\\r'; sleep 6; printf '\\\\033'; sleep 1; printf '\\\\003')\";\n"
            "  const claudeCommand = \"claude --tools \\\"\\\"\";\n"
            "  if (process.platform === \"darwin\") {\n"
            "    return `${feed} | script -q /dev/null ${claudeCommand}`;\n"
            "  }\n"
            "  return `${feed} | script -q -e -f -c ${quoteForShell(claudeCommand)} /dev/null`;\n"
            "}\n\n"
            "export async function captureClaudeCliUsageText() {}\n"
        )
        subprocess.run([
            "git", "-C", str(self.vendor), "apply",
            str(ROOT / "patches/paperclip/0001-bound-claude-quota-probe.patch"),
        ], check=True)
        apply_vendor_patches(ROOT, "paperclip", self.vendor)
        self.assertIn("timeout --signal=TERM --kill-after=1s 10s", source.read_text())
        self.assertIn(
            "issue.execution_recovery_reconciled",
            (self.vendor / "server/src/services/execution-recovery-resolution.ts").read_text(),
        )
        self.assertIn(
            "timeoutMs > 0 ? { responseTimeoutMs: timeoutMs } : {}",
            (self.vendor / "server/src/adapters/http/execute.ts").read_text(),
        )


if __name__ == "__main__":
    unittest.main()
