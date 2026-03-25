from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_batch_scan import _resolve_image_dir


class RunBatchScanTests(unittest.TestCase):
    def test_cli_image_dir_override_is_used(self) -> None:
        project_root = Path("/project-root")
        with tempfile.TemporaryDirectory() as tmpdir:
            image_dir = Path(tmpdir)

            resolved = _resolve_image_dir(project_root, str(image_dir))

        self.assertEqual(resolved, image_dir)


if __name__ == "__main__":
    unittest.main()
