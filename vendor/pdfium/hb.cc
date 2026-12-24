// HarfBuzz is private to PDFium. Skia ships its own, independently configured
// copy in the same process. Keep both C and C++ names scoped, including the
// OpenType template instantiations. System headers must stay in the global scope.
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cerrno>
#include <cfloat>
#include <climits>
#include <cmath>
#include <cstdarg>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctype.h>
#include <functional>
#include <initializer_list>
#include <limits>
#include <locale.h>
#include <math.h>
#include <memory>
#include <mutex>
#include <new>
#include <string>
#include <type_traits>
#include <utility>

#if defined(_WIN32)
#include <windows.h>
#include <winapifamily.h>
#include <intrin.h>
#else
#include <unistd.h>
#include <pthread.h>
#endif
#if defined(__APPLE__)
#include <xlocale.h>
#endif
#if defined(__SSE2__)
#include <emmintrin.h>
#endif
#if defined(__ARM_NEON)
#include <arm_neon.h>
#endif

#define HB_BEGIN_DECLS
#define HB_END_DECLS
// hb-shaper.hh and hb-unicode.hh use explicit C linkage, independent of
// HB_BEGIN_DECLS. Only the fallback and OpenType shapers are compiled.
#define _hb_ot_shape scoop_pdfium_hb_ot_shape
#define _hb_ot_shaper_face_data_create scoop_pdfium_hb_ot_shaper_face_data_create
#define _hb_ot_shaper_face_data_destroy scoop_pdfium_hb_ot_shaper_face_data_destroy
#define _hb_ot_shaper_font_data_create scoop_pdfium_hb_ot_shaper_font_data_create
#define _hb_ot_shaper_font_data_destroy scoop_pdfium_hb_ot_shaper_font_data_destroy
#define _hb_fallback_shape scoop_pdfium_hb_fallback_shape
#define _hb_fallback_shaper_face_data_create scoop_pdfium_hb_fallback_shaper_face_data_create
#define _hb_fallback_shaper_face_data_destroy scoop_pdfium_hb_fallback_shaper_face_data_destroy
#define _hb_fallback_shaper_font_data_create scoop_pdfium_hb_fallback_shaper_font_data_create
#define _hb_fallback_shaper_font_data_destroy scoop_pdfium_hb_fallback_shaper_font_data_destroy
#define hb_ucd_get_unicode_funcs scoop_pdfium_hb_ucd_get_unicode_funcs

namespace scoop_pdfium_hb {
#include "hb-config.hh"
#include "hb.h"
#include "hb-subset.h"
}

// hb-cplusplus.hh specializes std::hash and must be included at global scope.
using namespace scoop_pdfium_hb;
#include "hb-cplusplus.hh"

namespace scoop_pdfium_hb {
#include "harfbuzz-subset.cc"
}  // namespace scoop_pdfium_hb
