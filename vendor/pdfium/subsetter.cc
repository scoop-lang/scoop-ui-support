// Only PDFium's subsetter consumes HarfBuzz.
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define HB_BEGIN_DECLS
#define HB_END_DECLS
namespace scoop_pdfium_hb {
#include <hb.h>
#include <hb-subset.h>
}
using namespace scoop_pdfium_hb;
#include "core/fpdfapi/edit/cpdf_fontsubsetter.cpp"
