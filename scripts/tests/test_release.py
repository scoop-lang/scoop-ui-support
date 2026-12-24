"""Release validation must not need GN, the network or a target SDK."""

import hashlib
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_skia as skia
import release
import source


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_catalog(self):
        rows = release.matrix()
        expected = {("skia", target) for target in skia.TARGETS}
        expected.add(("skia-webgpu", release.WASM))
        self.assertCountEqual([(r["component"], r["target"]) for r in rows], expected)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            release.checksums(self.root)
        for component, target in expected:
            (self.root / release.archive_name(component, target)).write_bytes(b"test")
        release.checksums(self.root)
        lines = (self.root / "SHA256SUMS").read_text().splitlines()
        self.assertEqual(len(lines), len(expected))
        self.assertTrue(all(s.startswith(hashlib.sha256(b"test").hexdigest()) for s in lines))

    def test_only_apple_sdks_require_apple_silicon(self):
        full = release.matrix()
        normal = release.matrix(apple=False)
        self.assertEqual(len(full) - len(normal), 4)
        for row in full:
            if row["os"] in ("darwin", "ios"):
                self.assertEqual(row["runner"], "macos-26")
                self.assertNotIn(row, normal)
            else:
                self.assertIn(row, normal)
                self.assertFalse(row["runner"].startswith(("macos", "xcode")))
        for platform in ("hmos", "android"):
            cross = next(r for r in normal if r["os"] == platform)
            self.assertEqual(cross["runner"], "ubuntu-26.04")

    def test_android_extends_the_existing_skia_release(self):
        lock = release.ROOT / "vendor/skia-v0.1.1.sha256"
        previous = {line.split()[1] for line in lock.read_text().splitlines()}
        current = {
            release.archive_name(row["component"], row["target"]) for row in release.matrix()
        }
        self.assertEqual(current, previous | {"skia-aarch64-linux-android.tar.xz"})

    def test_locked_sources(self):
        required = [
            *skia.PACKAGES,
            *skia.build_skia_windows.PACKAGES,
            skia.FREETYPE_PACKAGE,
            skia.ZLIB_PACKAGE,
            skia.BROTLI_PACKAGE,
            (skia.VMA, "", ""),
        ]
        sources = source.checksums()
        self.assertCountEqual(
            [key.rsplit(".tar.", 1)[0] for key in sources], [name for name, _, _ in required]
        )
        for value in sources.values():
            self.assertRegex(value, "^[0-9a-f]{64}$")

    @patch("source.subprocess.run")
    def test_rejects_corrupt_input(self, download):
        filename = next(iter(source.checksums()))
        (self.root / filename).write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            source.obtain(filename.rsplit(".tar.", 1)[0], self.root)
        download.assert_not_called()

    def test_only_sdk_and_licenses_are_published(self):
        for header in (
            "include/core/SkCanvas.h",
            "include/docs/SkPDFDocument.h",
            "modules/skparagraph/include/Paragraph.h",
            "third_party/externals/harfbuzz/src/hb.h",
            "include/encode/SkWebpEncoder.h",
            "include/codec/SkWebpDecoder.h",
            "include/config/SkUserConfig.h",
        ):
            path = self.root / "include/skia" / header
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        (self.root / "other.a").touch()
        (self.root / skia.LIBRARY).write_bytes(b"!<arch>\n.")
        out = self.root / "dist"
        with self.assertRaisesRegex(ValueError, "variant"):
            release.package("skia-webgpu", release.WASM, self.root, out)
        path = release.package("skia", release.WASM, self.root, out)
        with tarfile.open(path) as archive:
            self.assertNotIn("other.a", archive.getnames())
            self.assertIn("licenses/skia/LICENSE-libwebp", archive.getnames())
            identity = json.load(archive.extractfile("support.json"))
            self.assertEqual(identity["target"], release.WASM)
            self.assertEqual(identity["component"], "skia")
