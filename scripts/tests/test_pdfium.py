"""Offline checks for PDFium acquisition, archive identity and ABI validation."""

import io
import json
import struct
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pdfium
from release import matrix


class PdfiumTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)

    def test_separate_matrix_and_lock(self):
        supported = {
            item["target"]
            for item in matrix()
            if item["os"] in ("linux", "windows", "darwin", "ios")
        }
        self.assertEqual(supported, pdfium.TARGETS.keys())
        self.assertEqual(len(pdfium.lock()), 7)
        for target in supported:
            info = pdfium.identity(target)
            self.assertEqual(info["target"], target)
            self.assertEqual(info["component"], "pdfium")
            self.assertEqual(info["abi"], "pdfium-c")
            self.assertTrue(info["features"]["agg"])
            self.assertFalse(any(info["features"][k] for k in ("skia", "xfa", "v8")))
            self.assertRegex(info["upstream"]["sha256"], r"^[0-9a-f]{64}$")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            pdfium.checksums(self.cache)

    @patch("pdfium.subprocess.run")
    def test_check_cache_before_use(self, download):
        name = "pdfium-mac-arm64.tgz"
        with self.assertRaises(FileNotFoundError):
            pdfium.obtain(name, self.cache, True)
        (self.cache / name).write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            pdfium.obtain(name, self.cache, False)
        download.assert_not_called()

    def test_different_apple_platforms_same_cpu(self):
        library = bytearray(128)
        struct.pack_into("<6I", library, 0, 0xFEEDFACF, 0x100000C, 0, 6, 1, 24)
        struct.pack_into("<III", library, 32, 0x32, 24, 7)
        pdfium.check_binary("ios-simulator-arm64", library)
        for wrong in ("ios-device-arm64", "mac-arm64", "mac-x64"):
            with self.assertRaisesRegex(ValueError, "platform"):
                pdfium.check_binary(wrong, library)

    def test_package_and_recheck(self):
        binary = bytearray(128)
        binary[:6] = b"\x7fELF\x02\x01"
        struct.pack_into("<HH", binary, 16, 3, 62)
        source = {
            "VERSION": b"MAJOR=162\nMINOR=0\nBUILD=8230\nPATCH=0\n",
            "revinfo.json": json.dumps({"pdfium": {"rev": pdfium.REVISION}}).encode(),
            "args.gn": (
                b'target_os = "linux"\ntarget_cpu = "x64"\n'
                b"is_debug = false\npdf_enable_xfa = false\npdf_enable_v8 = false\n"
            ),
            "lib/libpdfium.so": bytes(binary),
            "LICENSE": b"license",
            "include/fpdfview.h.orig": b"old",
            "unused": b"ignore",
        }
        for name in (
            "view",
            "_doc",
            "_edit",
            "_text",
            "_progressive",
            "_searchex",
            "_transformpage",
        ):
            source["include/fpdf" + name + ".h"] = b"test"
        for name in ("pdfium", "agg23", "icu", "freetype", "harfbuzz", "extra"):
            source["licenses/" + name + ".txt"] = b"test"
        path = self.cache / "input.tgz"
        with tarfile.open(path, "w:gz") as archive:
            for name, data in source.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
        target = "x86_64-unknown-linux-gnu"
        with patch("pdfium.obtain", return_value=path):
            package = pdfium.package(target, output=self.cache)
            first = package.read_bytes()
            self.assertEqual(first, pdfium.package(target, output=self.cache).read_bytes())
        files = pdfium.read_files(package)
        self.assertIn("licenses/pdfium/extra.txt", files)
        self.assertNotIn("include/pdfium/fpdfview.h.orig", files)
        self.assertNotIn("unused", files)
        pdfium.validate(target, files)
        with self.assertRaisesRegex(ValueError, "identity"):
            pdfium.validate("aarch64-unknown-linux-gnu", files)
        with self.assertRaisesRegex(ValueError, "flags"):
            pdfium.validate(
                target, {**files, "build/args.gn": source["args.gn"] + b"pdf_enable_v8 = true\n"}
            )
        with self.assertRaisesRegex(ValueError, "architecture"):
            pdfium.check_binary("linux-arm64", binary)
        del files["licenses/pdfium/pdfium.txt"]
        with self.assertRaisesRegex(ValueError, "Missing SDK"):
            pdfium.validate(target, files)

    def test_unexpected_archive_members(self):
        for name, kind in [("../lib.so", tarfile.REGTYPE), ("lib/lib.so", tarfile.SYMTYPE)]:
            path = self.cache / "input.tar"
            with tarfile.open(path, "w") as archive:
                entry = tarfile.TarInfo(name)
                entry.type = kind
                archive.addfile(entry)
            with self.assertRaisesRegex(ValueError, "member"):
                pdfium.read_files(path)
