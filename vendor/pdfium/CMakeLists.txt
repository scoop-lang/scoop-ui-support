cmake_minimum_required(VERSION 3.24)
project(scoop_pdfium LANGUAGES C CXX)

if(NOT EXISTS "${PDFIUM_SOURCE}/public/fpdfview.h" OR NOT SCOOP_PYTHON)
  message(FATAL_ERROR "Use scripts/pdfium.py to prepare the locked source tree")
endif()
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_C_VISIBILITY_PRESET hidden)
set(CMAKE_CXX_VISIBILITY_PRESET hidden)
set(CMAKE_VISIBILITY_INLINES_HIDDEN ON)

include(files.cmake)
foreach(group CORE WINDOWS POSIX UNIX ANDROID APPLE FX_FREETYPE FX_AGG FX_LCMS2 FX_LIBOPENJPEG
              HIGHWAY JPEG JPEG12 JPEG16)
  list(TRANSFORM PDF_${group} PREPEND "${PDFIUM_SOURCE}/")
endforeach()

if(WIN32)
  set(platform ${PDF_WINDOWS})
  add_compile_definitions(WIN32_LEAN_AND_MEAN NOMINMAX _CRT_SECURE_NO_WARNINGS
                          _WIN32_WINNT=0x0A00 UNICODE _UNICODE)
elseif(ANDROID)
  set(platform ${PDF_POSIX} ${PDF_ANDROID})
  # NDK Release defaults include full debug information in every object.
  add_compile_options(-g0)
elseif(APPLE)
  set(platform ${PDF_POSIX} ${PDF_APPLE})
else()
  set(platform ${PDF_POSIX} ${PDF_UNIX})
endif()

if(MSVC)
  set(CMAKE_MSVC_RUNTIME_LIBRARY MultiThreadedDLL)
  add_compile_options(/bigobj "$<$<COMPILE_LANGUAGE:CXX>:/GR->")
  set(enable_rtti /GR)
else()
  add_compile_options(-O2 "$<$<COMPILE_LANGUAGE:CXX>:-fno-rtti>")
  if(EMSCRIPTEN)
    # Match Skia and Scoop's Wasm GC exception and longjmp configuration.
    add_compile_options(-sWASM_LEGACY_EXCEPTIONS=0 "$<$<COMPILE_LANGUAGE:C>:-sSUPPORT_LONGJMP=wasm>"
                        "$<$<COMPILE_LANGUAGE:CXX>:-fwasm-exceptions>")
  else()
    add_compile_options("$<$<COMPILE_LANGUAGE:CXX>:-fno-exceptions>")
  endif()
  set(enable_rtti -frtti)
endif()

set(third "${PDFIUM_SOURCE}/third_party")
set(hb "${third}/harfbuzz/src/src")
set(ft "${third}/freetype")
set(br "${third}/brotli/src/c")
set(icu "${third}/icu/source")
set(absl "${third}/abseil-cpp/absl")
include_directories("${PDFIUM_SOURCE}" "${icu}/common" "${ft}/include" "${ft}/src/include"
  "${third}/libjpeg_turbo/src" "${third}/highway/src" "${br}/include"
  "${third}/abseil-cpp" "${third}/libopenjpeg")
add_compile_definitions(
  PDF_USE_AGG PDF_ENABLE_FREETYPE FPDF_IMPLEMENTATION PDF_ENABLE_BROTLI OPJ_STATIC
  FT_CONFIG_MODULES_H="freetype-custom-config/ftmodule.h"
  FT_CONFIG_OPTIONS_H="freetype-custom-config/ftoption.h"
  U_STATIC_IMPLEMENTATION U_LIB_SUFFIX_C_NAME=_scoop_pdfium
  USE_LIBJPEG_TURBO=1 MANGLE_JPEG_NAMES)

# Chromium's own zlib and JPEG prefixes are shared with other Chromium builds.
# Compile each codec twice with identical options. The first pass is only a
# symbol probe, never an input to the installed archive.
file(GLOB brotli_src "${br}/common/*.c" "${br}/dec/*.c")
set(zlib_src adler32.c compress.c cpu_features.c crc32.c deflate.c inffast.c inflate.c
             inftrees.c trees.c uncompr.c zutil.c)
list(TRANSFORM zlib_src PREPEND "${third}/zlib/")
set(private_names "${CMAKE_CURRENT_BINARY_DIR}/private_names.h")

# This file-local Little CMS helper has external C linkage. Qualify it
# before probing so its pragma never matches CFX_Matrix::IsIdentity().
set_property(SOURCE "${third}/lcms/src/src/cmstypes.c" APPEND PROPERTY
             COMPILE_DEFINITIONS IsIdentity=cmsMHC2IsIdentity)

function(use_private_names target)
  target_sources(${target} PRIVATE "${private_names}")
  if(MSVC)
    target_compile_options(${target} PRIVATE "/FI${private_names}")
  else()
    target_compile_options(${target} PRIVATE -include "${private_names}")
  endif()
endfunction()

function(link_codecs archive)
  set(font "${archive}_font")
  set(zlib "${archive}_zlib")
  set(image "${archive}_image")
  add_library(${font} OBJECT ${PDF_FX_FREETYPE} ${brotli_src})
  target_compile_definitions(${font} PRIVATE FT2_BUILD_LIBRARY)
  target_include_directories(${font} PRIVATE "${br}")
  add_library(${zlib} OBJECT ${zlib_src})
  # Upstream's portable source list does not include SIMD dispatch objects.
  target_compile_definitions(${zlib} PRIVATE CPU_NO_SIMD)
  add_library(${image} OBJECT ${PDF_FX_LCMS2} ${PDF_FX_LIBOPENJPEG})
  set(codecs ${font} ${zlib} ${image})

  add_library(${archive}_jpeg8 OBJECT ${PDF_JPEG} ${PDF_JPEG12} ${PDF_JPEG16})
  add_library(${archive}_jpeg12 OBJECT ${PDF_JPEG12} ${PDF_JPEG16})
  add_library(${archive}_jpeg16 OBJECT ${PDF_JPEG16})
  foreach(bits IN ITEMS 8 12 16)
    set(jpeg "${archive}_jpeg${bits}")
    target_compile_definitions(${jpeg} PRIVATE NO_GETENV NO_PUTENV BITS_IN_JSAMPLE=${bits})
    list(APPEND codecs ${jpeg})
  endforeach()
  if(NOT archive STREQUAL "probe")
    foreach(codec IN LISTS codecs)
      use_private_names(${codec})
    endforeach()
  endif()
  target_link_libraries(${archive} PRIVATE ${codecs})
endfunction()

add_library(probe STATIC)
link_codecs(probe)
add_custom_command(OUTPUT "${private_names}"
  COMMAND "${SCOOP_PYTHON}" "${CMAKE_CURRENT_SOURCE_DIR}/../../scripts/pdfium_symbols.py"
          "${CMAKE_NM}" "$<TARGET_FILE:probe>" "${private_names}" "${CMAKE_SYSTEM_NAME}"
  DEPENDS probe ../../scripts/pdfium_symbols.py ../../scripts/pdfium_objects.py VERBATIM)

# Small, checked source overlays for the pinned upstream revision. Keep
# changes in the build tree so all SDKs share the same verified input.
function(overlay relative before after)
  file(READ "${PDFIUM_SOURCE}/${relative}" original)
  string(REPLACE "${before}" "${after}" adapted "${original}")
  if(adapted STREQUAL original)
    message(FATAL_ERROR "Review obsolete PDFium overlay for ${relative}")
  endif()
  file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/compat/${relative}"
       CONTENT "${adapted}" @ONLY)
endfunction()

if(WIN32)
  # fx_dib.h exports fxge::FXDIB_ResampleOptions. The extra global forward
  # declaration in the GDI display driver conflicts with that using-declaration.
  overlay(core/fxge/win32/cgdi_display_driver.h "struct FXDIB_ResampleOptions;"
          "#include \"core/fxge/dib/fx_dib.h\"")
  include_directories(BEFORE "${CMAKE_CURRENT_BINARY_DIR}/compat")
endif()

if(MINGW)
  # Use the Windows CRT's matched aligned allocation and release APIs under
  # both Clang front ends. Do not impersonate MSVC.
  set(memory core/fxcrt/fx_memory)
  foreach(ext IN ITEMS h cpp)
    overlay("${memory}.${ext}" "defined(COMPILER_MSVC)" "defined(_WIN32)")
  endforeach()
  list(REMOVE_ITEM PDF_CORE "${PDFIUM_SOURCE}/${memory}.cpp")
  list(APPEND PDF_CORE "${CMAKE_CURRENT_BINARY_DIR}/compat/${memory}.cpp")
endif()

# PDFium's own producers and our bridges share the exact internal ABI.
file(GLOB extensions CONFIGURE_DEPENDS extensions/*.cpp extensions/*.h)
set_property(SOURCE ${extensions} APPEND PROPERTY INCLUDE_DIRECTORIES "${PDFIUM_SOURCE}/public")
add_library(core OBJECT ${PDF_CORE} ${platform} ${extensions} subsetter.cc
  ${PDF_FX_AGG} ${PDF_HIGHWAY})
# Exclude SVE for the alignment constraints in PDFium's Highway recipe.
# Preserve Highway's compiler-specific checks for other SIMD instruction sets.
set_source_files_properties(${PDF_HIGHWAY}
  "${PDFIUM_SOURCE}/core/fxge/dib/cfx_scanlinecompositor_hwy.cpp"
  "${PDFIUM_SOURCE}/core/fxge/dib/cfx_dibitmap_hwy.cpp"
  "${PDFIUM_SOURCE}/core/fxge/dib/cstretchengine_hwy.cpp"
  PROPERTIES COMPILE_DEFINITIONS HWY_DISABLED_TARGETS=HWY_ALL_SVE)
use_private_names(core)
set_property(SOURCE subsetter.cc APPEND PROPERTY INCLUDE_DIRECTORIES "${hb}")
add_library(harfbuzz OBJECT hb.cc)
target_include_directories(harfbuzz PRIVATE "${hb}")
target_compile_definitions(harfbuzz PRIVATE HB_NO_PRAGMA_GCC_DIAGNOSTIC_ERROR
                                            HB_NO_PRAGMA_GCC_DIAGNOSTIC_WARNING)

# ICU's bidi and character property tables are compiled into icuuc.
file(STRINGS "${icu}/common/sources.txt" icu_src REGEX "^[a-z0-9_]+[.]cpp$")
list(TRANSFORM icu_src PREPEND "${icu}/common/")
add_library(icu OBJECT ${icu_src} "${icu}/stubdata/stubdata.cpp")
# These global implementation types and functions bypass ICU's urename.h.
# Rename the types before C++ mangling, including constructors and destructors.
target_compile_definitions(icu PRIVATE U_COMMON_IMPLEMENTATION
  UCaseMap=scoop_pdfium_private_UCaseMap CReg=scoop_pdfium_private_CReg
  uprv_detectWindowsTimeZone=scoop_pdfium_private_uprv_detectWindowsTimeZone
  uprv_getDefaultCodepage=scoop_pdfium_private_uprv_getDefaultCodepage)
target_compile_options(icu PRIVATE ${enable_rtti})

add_library(abseil OBJECT sampling.cc
  "${absl}/container/internal/raw_hash_set.cc" "${absl}/base/internal/raw_logging.cc"
  "${absl}/base/log_severity.cc" "${absl}/base/throw_delegate.cc" "${absl}/hash/internal/hash.cc" "${absl}/hash/internal/city.cc")

# Only object libraries here. No import library or nested archive can satisfy
# the static SDK contract.
add_library(scoop_pdfium STATIC)
link_codecs(scoop_pdfium)
target_link_libraries(scoop_pdfium PRIVATE core harfbuzz icu abseil)

# Detect the toolchain feature directly instead of relying on the OS version.
include(CheckCXXSourceCompiles)
check_cxx_source_compiles("
  #include <algorithm>
  int main() {
    const int* p = nullptr;
    return std::lexicographical_compare_three_way(p, p, p, p) != 0;
  }" HAVE_THREE_WAY_ALGORITHM)
if(NOT HAVE_THREE_WAY_ALGORITHM)
  # Shadow only the span header. Do not change std or the verified checkout.
  file(READ "${PDFIUM_SOURCE}/core/fxcrt/span.h" span)
  string(REPLACE "std::lexicographical_compare_three_way" "::scoop_pdfium::Compare" span "${span}")
  file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/compat/core/fxcrt/span.h"
       CONTENT "#include \"compare.h\"\n${span}" @ONLY)
  target_include_directories(core BEFORE PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/compat"
                                                 "${CMAKE_CURRENT_SOURCE_DIR}")
endif()
# The installed SDK is extracted by scripts/pdfium.py after packaging. Force
# every archive member into the test link, including otherwise unused codecs.
set(sdk "${CMAKE_CURRENT_BINARY_DIR}/sdk")
set(test "${CMAKE_CURRENT_SOURCE_DIR}/../../scripts/tests/pdfium_smoke.c")
set(archive "${sdk}/lib/${CMAKE_STATIC_LIBRARY_PREFIX}scoop_pdfium${CMAKE_STATIC_LIBRARY_SUFFIX}")
if(OHOS_NATIVE)
  add_library(pdfium_check SHARED EXCLUDE_FROM_ALL "${test}")
else()
  add_executable(pdfium_check EXCLUDE_FROM_ALL "${test}")
endif()
set_property(TARGET pdfium_check PROPERTY LINKER_LANGUAGE CXX)
target_include_directories(pdfium_check BEFORE PRIVATE "${sdk}/include/pdfium")
if(MSVC)
  target_compile_options(pdfium_check PRIVATE /UNDEBUG)
  target_link_options(pdfium_check PRIVATE "/WHOLEARCHIVE:${archive}")
  target_link_libraries(pdfium_check PRIVATE "${archive}")
else()
  target_compile_options(pdfium_check PRIVATE -UNDEBUG)
  if(APPLE)
    target_link_options(pdfium_check PRIVATE "LINKER:-force_load,${archive}")
    target_link_libraries(pdfium_check PRIVATE "-framework CoreFoundation" "-framework CoreGraphics")
  else()
    target_link_libraries(pdfium_check PRIVATE "-Wl,--whole-archive" "${archive}" "-Wl,--no-whole-archive")
  endif()
endif()
set_property(TARGET pdfium_check APPEND PROPERTY LINK_DEPENDS "${archive}")
if(WIN32)
  target_link_libraries(pdfium_check PRIVATE advapi32 gdi32 user32)
  if(MINGW)
    # Resolve the matching libc++ and unwinder at link time. A machine-wide
    # DLL on PATH may be missing or target the other MinGW CRT.
    target_link_options(pdfium_check PRIVATE -static)
  endif()
elseif(EMSCRIPTEN)
  target_link_options(pdfium_check PRIVATE -fwasm-exceptions -sWASM_LEGACY_EXCEPTIONS=0
                     -sALLOW_MEMORY_GROWTH -sENVIRONMENT=node)
elseif(OHOS_NATIVE)
  file(GLOB runtime "${OHOS_NATIVE}/llvm/lib/clang/*/lib/aarch64-linux-ohos/libclang_rt.builtins.a")
  target_link_options(pdfium_check PRIVATE -nostdlib -fuse-ld=lld -Wl,--no-undefined)
  target_link_directories(pdfium_check PRIVATE "${OHOS_NATIVE}/llvm/lib/aarch64-linux-ohos"
                           "${CMAKE_SYSROOT}/usr/lib/aarch64-linux-ohos")
  target_link_libraries(pdfium_check PRIVATE c++_shared m dl c ${runtime})
elseif(ANDROID)
  target_link_libraries(pdfium_check PRIVATE dl)
elseif(UNIX AND NOT APPLE)
  target_link_libraries(pdfium_check PRIVATE pthread dl)
endif()
