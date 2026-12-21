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

    def scenario(self, collision=None, failure=False):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            root = Path(directory)
            (root / "src/bin").mkdir(parents=True)
            (root / "tests").mkdir()
            (root / "tools").mkdir()
            shutil.copy(Path(__file__).parent.parent / "rebuild_benchmark.sh", root)
            (root / "tests/benchmark.rs").write_text("const CAPACITY: usize = 2;\n")
            (root / "Cargo.toml").write_text("[dev-dependencies]\n")
            (root / "README.md").write_text("<!-- benchmark --><!-- benchmark -->")
            (root / "src/bin/local.rs").write_text("fn main() {}\n")
            if collision == "file":
                (root / "src/bin/benchmark.rs").write_text("existing source")
            if collision == "symlink":
                (root / "src/bin/benchmark.rs").symlink_to("missing.rs")
            for name, body in {
                "sed": "exit 0",
                "git": "exit 0",
                "cargo": 'echo "$*" >> calls\n' + (
                    "exit 1" if failure else
                    "mkdir -p target/release\nprintf '#!/bin/sh\\nprintf \"micromap::Map\\\\t1\\\\n\"\\n' > target/release/benchmark\nchmod +x target/release/benchmark"
                ),
            }.items():
                path = root / "tools" / name
                path.write_text("#!/bin/sh\n" + body + "\n")
                path.chmod(0o755)
            result = subprocess.run(
                ["bash", "rebuild_benchmark.sh"], cwd=root,
                env={**os.environ, "PATH": str(root / "tools") + os.pathsep + os.environ["PATH"]},
                capture_output=True, timeout=10,
            )
            path = root / "src/bin/benchmark.rs"
            return (
                result.returncode,
                (root / "src/bin/local.rs").read_text() if (root / "src/bin/local.rs").exists() else None,
                path.read_text() if path.exists() else path.is_symlink(),
                (root / "calls").read_text() if (root / "calls").exists() else "",
            )

    def test_preserves_sources_after_success(self):
        self.assertEqual(self.scenario(), (0, "fn main() {}\n", False, "build --release --bin benchmark\n" * 7), "Benchmark did not preserve unrelated sources and clean its own file")

    def test_preserves_sources_after_failure(self):
        self.assertEqual(self.scenario(failure=True), (1, "fn main() {}\n", False, "build --release --bin benchmark\n"), "Failed build did not preserve unrelated sources and clean its own file")

    def test_refuses_existing_source(self):
        self.assertEqual(self.scenario(collision="file"), (1, "fn main() {}\n", "existing source", ""), "Benchmark did not refuse an existing source before building")

    def test_refuses_dangling_symlink(self):
        self.assertEqual(self.scenario(collision="symlink"), (1, "fn main() {}\n", True, ""), "Benchmark did not preserve the dangling symlink before building")


if __name__ == "__main__":
    unittest.main()
