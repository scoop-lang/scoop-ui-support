"""Offline regressions for source pinning, ABI identity and static archives."""

import io
import json
import os
import struct
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pdfium
import pdfium_build
import pdfium_ci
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
        targets = {item["target"] for item in matrix()}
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

    def test_android_uses_ndk_api_30_and_static_cpp(self):
        target = "aarch64-linux-android"
        toolchain = self.cache / "build/cmake/android.toolchain.cmake"
        with patch.dict(os.environ, ANDROID_NDK_HOME=str(self.cache)):
            with self.assertRaises(FileNotFoundError):
                pdfium_build.compiler_options(target, None, None)
            toolchain.parent.mkdir(parents=True)
            toolchain.touch()
            flags = pdfium_build.compiler_options(target, None, None)
        self.assertEqual(flags["CMAKE_TOOLCHAIN_FILE"], toolchain)
        self.assertEqual(flags["ANDROID_ABI"], "arm64-v8a")
        self.assertEqual(flags["ANDROID_PLATFORM"], "android-30")
        self.assertEqual(flags["ANDROID_STL"], "c++_static")
        self.assertEqual(pdfium_ci.compiler_flags(target), [])

        elf = bytearray(64)
        elf[:6] = b"\x7fELF\x02\x01"
        for kind, arch in ((1, 183), (1, 62), (3, 183)):
            struct.pack_into("<HH", elf, 16, kind, arch)
            self.assertEqual(
                pdfium_objects.matches(elf, pdfium.TARGETS[target]), (kind, arch) == (1, 183)
            )

    @patch("pdfium.prepare")
    def test_reviewed_android_recipe_only_rebuilds_the_new_target(self, _):
        android = "aarch64-linux-android"
        for recipe, apple, limited in [
            (pdfium_ci.ANDROID_RECIPE, "false", True),
            (pdfium_ci.ANDROID_RECIPE, "true", False),
            ("changed", "false", False),
        ]:
            output = io.StringIO()
            with (
                patch.dict(os.environ, REBUILD_APPLE=apple),
                patch("pdfium_ci.native_recipe", return_value=recipe),
                redirect_stdout(output),
            ):
                pdfium_ci.plan()
            values = dict(line.split("=", 1) for line in output.getvalue().splitlines())
            self.assertEqual(values["android_only"], str(limited).lower())
            rows = json.loads(values["matrix"])["include"]
            self.assertTrue(all("macos" not in row["runner"] for row in rows))
            expected = {android} if limited else {row["target"] for row in matrix(apple=False)}
            self.assertEqual({row["target"] for row in rows}, expected)

        def locked(filename):
            records = (pdfium.VENDOR / filename).read_text().splitlines()
            return {line.split()[1] for line in records}

        self.assertEqual(
            locked("pdfium-v0.3.1.sha256"),
            {f"pdfium-{name}.tar.xz" for name in pdfium.TARGETS if name != android},
        )
        self.assertEqual(
            locked("skia-v0.1.2.sha256"),
            {pdfium.archive_name(row["component"], row["target"]) for row in matrix()},
        )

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
