"""Check the standalone Skia recipe without requiring any target SDK."""

import os
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import build_skia
import build_skia_hmos
import build_skia_windows
from skia_support import TARGETS, Target

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


class SkiaRecipeTests(unittest.TestCase):
    def test_document_backend(self):
        for option in ("skia_enable_pdf", "skia_use_zlib", "skia_pdf_subset_harfbuzz"):
            self.assertTrue(build_skia.OPTIONS[option])
        self.assertIn("include", build_skia.HEADERS)
        self.assertIn("modules/skparagraph/include", build_skia.HEADERS)

    def test_image_formats(self):
        for codec, library in (("png", "libpng"), ("jpeg", "libjpeg_turbo"), ("webp", "libwebp")):
            self.assertFalse(build_skia.OPTIONS[f"skia_use_no_{codec}_encode"])
            for operation in ("encode", "decode"):
                self.assertTrue(build_skia.OPTIONS[f"skia_use_{library}_{operation}"])
        self.assertFalse(build_skia.OPTIONS["skia_use_system_libwebp"])

    def test_target_architectures(self):
        for name, target in TARGETS.items():
            with self.subTest(name):
                self.assertEqual(target.arch, name.split("-")[0])
                self.assertEqual(
                    target.gn_cpu,
                    {"aarch64": "arm64", "x86_64": "x64", "wasm32": "wasm"}[target.arch],
                )

    def test_windows_architecture_flag(self):
        for name, target in TARGETS.items():
            if target.os == "windows":
                flag = "-march=x86-64"
                if "-msvc-" in name:
                    flag = "/clang:" + flag
                self.assertEqual(build_skia_windows.compiler_arch_flag(target), flag)
        for variant, prefix in (("msvc-ucrt", "/clang:"), ("mingw-ucrt", "")):
            target = Target("windows", "aarch64", variant)
            self.assertEqual(
                build_skia_windows.compiler_arch_flag(target), prefix + "-mcpu=generic"
            )

    @patch("shutil.which", side_effect=str)
    @patch("subprocess.check_output", return_value="-I/sdk/include")
    def test_linux_builds_both_renderers(self, *_):
        for arch in ("aarch64", "x86_64"):
            target = TARGETS[f"{arch}-unknown-linux-gnu"]
            flags, _ = build_skia.linux_configuration(Namespace(cc=None, cxx=None), target)
            self.assertTrue(flags["skia_use_vulkan"])
            self.assertTrue(flags["skia_use_gl"])
            self.assertTrue(flags["skia_use_egl"])
            self.assertEqual(flags["skia_gl_standard"], "gles")
            self.assertIn(target.cpu_flag, flags["extra_cflags"])

    @patch("shutil.which", side_effect=str)
    @patch("subprocess.check_output", return_value="/sdk")
    @patch.dict(os.environ, MACOSX_DEPLOYMENT_TARGET="15.1", IPHONEOS_DEPLOYMENT_TARGET="17.3")
    def test_apple_platform_and_deployment_flags(self, *_):
        for name, triple in (
            ("aarch64-apple-darwin", "arm64-apple-macos15.1"),
            ("x86_64-apple-darwin", "x86_64-apple-macos15.1"),
            ("aarch64-apple-ios", "arm64-apple-ios17.3"),
            ("aarch64-apple-ios-sim", "arm64-apple-ios17.3-simulator"),
        ):
            args = Namespace(cc=None, cxx=None, sdk=None)
            options, _ = build_skia.apple_configuration(args, TARGETS[name])
            for flags in ("extra_cflags", "extra_asmflags", "extra_ldflags"):
                self.assertIn(triple, options[flags])

    @patch("shutil.which", side_effect=str)
    def test_ohos_uses_the_selected_sysroot(self, *_):
        name = "aarch64-unknown-linux-ohos"
        args = Namespace(cc="clang", cxx=None, target=name, native_sysroot=Path("sdk/sysroot"))
        options, _ = build_skia_hmos.configuration(args, TARGETS[name])
        self.assertIn("--target=" + name, options["extra_cflags"])
        self.assertIn("--sysroot=sdk/sysroot", options["extra_cflags"])
        self.assertFalse(options["skia_use_system_freetype2"])

    @patch("shutil.which", side_effect=str)
    @patch("platform.system", return_value="Linux")
    def test_android_uses_ndk_api_30_and_bundled_codecs(self, *_):
        target = TARGETS["aarch64-linux-android"]
        options, tools = build_skia.android_configuration(Path("ndk"), target)
        self.assertEqual(options["target_os"], "android")
        self.assertEqual(options["target_cpu"], "arm64")
        self.assertEqual(options["ndk"], "ndk")
        self.assertEqual(options["ndk_api"], 30)
        self.assertEqual(
            Path(tools[-1]), Path("ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-ar")
        )
        self.assertTrue(options["skia_use_gl"])
        self.assertTrue(options["skia_use_egl"])
        self.assertTrue(options["skia_use_freetype_woff2"])
        self.assertFalse(options["skia_use_system_freetype2"])
        self.assertFalse(options["skia_use_ndk_images"])

    @patch("shutil.which", side_effect=str)
    def test_wasm_webgpu_is_optional(self, *_):
        for webgpu in (True, False):
            args = Namespace(cc="emcc", cxx=None, webgpu=webgpu)
            options, _ = build_skia.wasm_configuration(args)
            self.assertTrue(options["skia_use_webgl"])
            self.assertTrue(options["skia_wasm_simd"])
            self.assertTrue(options["skia_use_freetype_woff2"])
            for feature in ("skia_enable_graphite", "skia_use_dawn", "skia_use_webgpu"):
                self.assertEqual(options[feature], webgpu)
            self.assertEqual("--use-port=emdawnwebgpu" in options["extra_cflags_cc"], webgpu)

    def test_standalone_cli_rejects_webgpu_on_native_targets(self):
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run(
                [
                    sys.executable,
                    "-E",
                    "-s",
                    SCRIPTS / "build_skia.py",
                    "--target",
                    "x86_64-unknown-linux-gnu",
                    "--build-dir",
                    "work",
                    "--webgpu",
                ],
                cwd=cwd,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("--webgpu requires", result.stderr)
            self.assertFalse((Path(cwd) / "work").exists())


if __name__ == "__main__":
    unittest.main()
