# SPDX-FileCopyrightText: Copyright (c) 2023-2026 Yegor Bugayenko
# SPDX-License-Identifier: MIT

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class RebuildBenchmark(unittest.TestCase):
    """The benchmark script preserves sources owned by the checkout."""

    def scenario(self, collision=None, failure=False, edit=False, target_dir=None, decoy=False):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            root = Path(directory)
            (root / "src/bin").mkdir(parents=True)
            (root / "tests").mkdir()
            (root / "tools").mkdir()
            shutil.copy(Path(__file__).parent.parent / "rebuild_benchmark.sh", root)
            (root / "tests/benchmark.rs").write_text("const CAPACITY: usize = 2;\n")
            (root / "Cargo.toml.index").write_text("[dev-dependencies]\n")
            (root / "Cargo.toml").write_text("[dev-dependencies]\n" + ('package_version = "0.0.1"\n' if edit else ""))
            (root / "README.md").write_text("<!-- benchmark --><!-- benchmark -->")
            (root / "src/bin/local.rs").write_text("fn main() {}\n")
            if collision == "file":
                (root / "src/bin/benchmark.rs").write_text("existing source")
            if collision == "symlink":
                (root / "src/bin/benchmark.rs").symlink_to("missing.rs")
            if decoy:
                (root / "target/release").mkdir(parents=True)
                (root / "target/release/benchmark").write_text("#!/bin/sh\nprintf 'decoy::Map\\t1\\n'\n")
                (root / "target/release/benchmark").chmod(0o755)
            for name, body in {
                "sed": f'exec "{shutil.which("sed")}" "$@"',
                "git": 'if [ "$*" = "restore Cargo.toml" ]; then cp Cargo.toml.index Cargo.toml; fi',
                "cargo": 'echo "$*" >> calls\n' + (
                    "exit 1" if failure else
                    'if [ "$1" != "run" ]; then exit 0; fi\n'
                    'dir=${CARGO_TARGET_DIR:-target}\n'
                    'mkdir -p "$dir/release"\n'
                    'printf \'#!/bin/sh\\nprintf "micromap::Map\\\\t1\\\\n"\\n\' > "$dir/release/benchmark"\n'
                    'chmod +x "$dir/release/benchmark"\n'
                    'while [ $# -gt 0 ] && [ "$1" != "--" ]; do shift; done\n'
                    'shift\n'
                    'exec "$dir/release/benchmark" "$@"'
                ),
            }.items():
                path = root / "tools" / name
                path.write_text("#!/bin/sh\n" + body + "\n")
                path.chmod(0o755)
            env = {**os.environ, "PATH": str(root / "tools") + os.pathsep + os.environ["PATH"]}
            if target_dir is not None:
                env["CARGO_TARGET_DIR"] = target_dir
            result = subprocess.run(
                ["bash", "rebuild_benchmark.sh"], cwd=root,
                env=env,
                capture_output=True, timeout=10,
            )
            path = root / "src/bin/benchmark.rs"
            table = root / "target/benchmark/table.md"
            return (
                result.returncode,
                (root / "src/bin/local.rs").read_text() if (root / "src/bin/local.rs").exists() else None,
                path.read_text() if path.exists() else path.is_symlink(),
                (root / "calls").read_text() if (root / "calls").exists() else "",
                (root / "Cargo.toml").read_text(),
                table.read_text() if table.exists() else None,
            )

    def test_preserves_sources_after_success(self):
        self.assertEqual(self.scenario()[:5], (0, "fn main() {}\n", False, "run --release --bin benchmark -- 1000000\n" * 7, "[dev-dependencies]\n"), "Benchmark did not preserve unrelated sources and clean its own file")

    def test_preserves_sources_after_failure(self):
        self.assertEqual(self.scenario(failure=True)[:5], (1, "fn main() {}\n", False, "run --release --bin benchmark -- 1000000\n", "[dev-dependencies]\n"), "Failed build did not preserve unrelated sources, clean its own file, and keep the manifest")

    def test_preserves_manifest_edits_after_success(self):
        self.assertEqual(self.scenario(edit=True)[:5], (0, "fn main() {}\n", False, "run --release --bin benchmark -- 1000000\n" * 7, '[dev-dependencies]\npackage_version = "0.0.1"\n'), "Benchmark did not preserve unstaged manifest edits after a successful rebuild")

    def test_refuses_existing_source(self):
        self.assertEqual(self.scenario(collision="file")[:5], (1, "fn main() {}\n", "existing source", "", "[dev-dependencies]\n"), "Benchmark did not refuse an existing source before building")

    def test_refuses_dangling_symlink(self):
        self.assertEqual(self.scenario(collision="symlink")[:5], (1, "fn main() {}\n", True, "", "[dev-dependencies]\n"), "Benchmark did not preserve the dangling symlink before building")

    def test_ignores_stale_binary_under_custom_target_dir(self):
        result = self.scenario(target_dir="bench-build", decoy=True)
        self.assertEqual(result[:5], (0, "fn main() {}\n", False, "run --release --bin benchmark -- 1000000\n" * 7, "[dev-dependencies]\n"), "Benchmark did not let Cargo resolve and launch the binary under the custom target directory")
        self.assertIn("micromap::Map", result[5], "Benchmark did not record the output of the custom build")
        self.assertNotIn("decoy", result[5], "Benchmark recorded the stale binary left in the default target directory")


if __name__ == "__main__":
    unittest.main()
