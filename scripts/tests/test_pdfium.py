"""Offline regressions for source pinning, ABI identity and static archives."""

import io
import struct
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pdfium
import pdfium_objects
import pdfium_sources
import pdfium_symbols
from release import matrix


def archive_member(name, data):
    header = f"{name:<16}{0:<12}{0:<6}{0:<6}{644:<8}{len(data):<10}`\n".encode()
    return header + data + b"\n" * (len(data) % 2)


class PdfiumTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = Path(directory.name)

    def test_static_sdk_for_each_reader_target(self):
        targets = {item["target"] for item in matrix()} - {"aarch64-linux-android"}
        self.assertEqual(targets, pdfium.TARGETS.keys())
        for target in targets:
            info = pdfium.identity(target)
            self.assertEqual(info["target"], target)
            self.assertEqual(info["abi"], "pdfium-c")
            self.assertEqual(info["linkage"], "static")
            extension = ".lib" if target.endswith("-msvc-ucrt") else ".a"
            self.assertTrue(info["library"].endswith(extension))
            self.assertTrue(info["features"]["agg"])
            self.assertFalse(any(info["features"][k] for k in ("skia", "xfa", "v8")))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            pdfium.checksums(self.cache)

    def source_archive(self, name, entries, timestamp=0):
        path = self.cache / name
        with tarfile.open(path, "w:gz") as archive:
            for key, data in entries:
                entry = tarfile.TarInfo(key)
                entry.size = len(data)
                entry.mtime = timestamp
                archive.addfile(entry, io.BytesIO(data))
        return path

    @patch("pdfium_sources.subprocess.run")
    def test_locked_tree_ignores_archive_time_and_order_only(self, download):
        records = [("foo/bar", b"x"), ("license", b"a")]
        spec = {
            "revision": "a" * 40,
            "dest": "third_party/test",
            "sha256": pdfium_sources.tree_digest(dict(records)),
        }
        name = f"test-{spec['revision']}.tar.gz"
        with self.assertRaises(FileNotFoundError):
            pdfium_sources.obtain("test", spec, self.cache, True)
        self.source_archive(name, reversed(records), 456)
        files = pdfium_sources.obtain("test", spec, self.cache, True)
        self.assertEqual(files["third_party/test/foo/bar"], b"x")
        self.source_archive(name, [("foo/bar", b"y"), records[1]])
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            pdfium_sources.obtain("test", spec, self.cache, False)
        download.assert_not_called()

    def test_invalid_tree_entries(self):
        for entries in [[("../escape", b"x")], [("file", b"x"), ("file", b"z")]]:
            with self.assertRaises(ValueError):
                pdfium_sources.archive_files(self.source_archive("test.tgz", entries))

    def test_apple_slices_have_distinct_platforms(self):
        obj = bytearray(128)
        struct.pack_into("<6I", obj, 0, 0xFEEDFACF, 0x100000C, 0, 1, 1, 24)
        struct.pack_into("<III", obj, 32, 0x32, 24, 7)
        for name, target in pdfium.TARGETS.items():
            self.assertEqual(pdfium_objects.matches(obj, target), name == "aarch64-apple-ios-sim")

    def test_reject_import_library_and_nested_archive(self):
        target = pdfium.TARGETS["x86_64-pc-windows-msvc-ucrt"]
        index = archive_member("/", b"index")
        for data in (b"!<arch>\n" + index, b"\x00\x00\xff\xff\0\0\x64\x86" + bytes(80)):
            with self.assertRaisesRegex(ValueError, "Object 1"):
                pdfium_objects.validate_library(
                    b"!<arch>\n" + index + archive_member("member.obj", data), target
                )

    def test_symbol_probe_does_not_touch_compiler_runtime_or_weak_symbols(self):
        symbols = "_FT_Init_FreeType T 10 12\n___chkstk T 0 1\n_weak W 0 1\n_malloc U 0 0"
        with patch("pdfium_symbols.subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = symbols
            names = pdfium_symbols.definitions("nm", "probe.a")
            self.assertEqual(list(pdfium_symbols.names(names, apple=True)), ["FT_Init_FreeType"])

    def test_coff_comdat_selection_controls_native_providers(self):
        # Both names appear as T in llvm-nm. NODUPLICATES (1) must remain
        # visible to the compatibility check; ANY (2) can be coalesced.
        symbol = struct.Struct("<8sIhHBB")
        table = bytearray()
        for section, name in enumerate((b"deflate", b"snprintf"), start=1):
            table.extend(symbol.pack(b".text", 0, section, 0, 3, 1))
            table.extend(struct.pack("<14xB3x", section))
            table.extend(symbol.pack(name, 0, section, 32, 2, 0))
        header = struct.pack("<HHIIIHH", 0x8664, 2, 0, 100, 6, 0, 0)
        archive = b"!<arch>\n" + archive_member("probe.obj", header + bytes(80) + table)
        self.assertEqual(list(pdfium_objects.coff_definitions(archive)), ["deflate"])

    def test_conflicting_definitions_fail_before_checksum_publication(self):
        target = "x86_64-unknown-linux-gnu"
        path = self.cache / f"skia-{target}.tar.xz"
        with tarfile.open(path, "w:xz") as sdk:
            entry = tarfile.TarInfo("libscoop_skia.a")
            entry.size = 4
            sdk.addfile(entry, io.BytesIO(b"skia"))
        with (
            patch("pdfium.definitions", return_value=["Cr_z_deflate"]),
            self.assertRaisesRegex(ValueError, "Cr_z_deflate"),
        ):
            pdfium.check_providers(target, b"pdfium", self.cache)
