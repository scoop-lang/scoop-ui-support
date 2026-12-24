// Link against the installed SDK only. A symbol from an encoder stub is not sufficient.
#include "include/codec/SkCodec.h"
#include "include/codec/SkJpegDecoder.h"
#include "include/codec/SkPngDecoder.h"
#include "include/codec/SkWebpDecoder.h"
#include "include/core/SkBitmap.h"
#include "include/core/SkCanvas.h"
#include "include/core/SkData.h"
#include "include/core/SkDocument.h"
#include "include/core/SkImage.h"
#include "include/core/SkStream.h"
#include "include/docs/SkPDFJpegHelpers.h"
#include "include/encode/SkPngEncoder.h"
#include "include/encode/SkWebpEncoder.h"
#include "third_party/externals/harfbuzz/src/hb.h"
#if defined(__EMSCRIPTEN__) || defined(SCOOP_TEST_BROTLI)
#include "include/ports/SkFontScanner_FreeType.h"
#endif
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string_view>

#ifdef SCOOP_TEST_BROTLI
// Pull the public decoder into the same binary as Skia's private copy.
extern "C" uint32_t BrotliDecoderVersion();
#endif

static bool roundTrip(const SkBitmap& src, sk_sp<SkData> data, bool lossless) {
    if (!data || !data->size()) return false;
    const SkCodecs::Decoder decoders[] = {SkPngDecoder::Decoder(), SkJpegDecoder::Decoder(),
                                          SkWebpDecoder::Decoder()};
    auto codec = SkCodec::MakeFromData(data, decoders);
    if (!codec || codec->dimensions() != src.dimensions()) return false;
    SkBitmap out;
    out.allocN32Pixels(src.width(), src.height(), true);
    if (codec->getPixels(out.pixmap()) != SkCodec::kSuccess) return false;
    return !lossless || !std::memcmp(out.getPixels(), src.getPixels(), src.computeByteSize());
}

int main() {
    SkBitmap src;
    src.allocN32Pixels(32, 32, true);
    src.eraseColor(SK_ColorRED);
    src.setImmutable();
    SkWebpEncoder::Options webp;
    webp.fCompression = SkWebpEncoder::Compression::kLossless;
    if (!roundTrip(src, SkPngEncoder::Encode(src.pixmap(), {}), true)) return 1;
    if (!roundTrip(src, SkJpegEncoder::Encode(src.pixmap(), {}), false)) return 2;
    if (!roundTrip(src, SkWebpEncoder::Encode(src.pixmap(), webp), true)) return 3;
    SkDynamicMemoryWStream dst;
    auto meta = SkPDF::JPEG::MetadataWithCallbacks();
    meta.fEncodingQuality = 85;
    auto doc = SkPDF::MakeDocument(&dst, meta);
    doc->beginPage(32, 32)->drawImage(src.asImage(), 0, 0);
    doc->endPage();
    doc->close();
    auto bytes = dst.detachAsData();
    std::string_view pdf(static_cast<const char*>(bytes->data()), bytes->size());
    if (pdf.find("/DCTDecode") == std::string_view::npos) return 4;
#if defined(__EMSCRIPTEN__) || defined(SCOOP_TEST_BROTLI)
    static constexpr unsigned char font[] = {
#include "triangle.inc"
    };
    SkMemoryStream stream(font, sizeof(font), false);
    int faces = 0;
    if (!SkFontScanner_Make_FreeType()->scanFile(&stream, &faces) || faces != 1) return 5;
    std::puts("WOFF2 decoded");
#endif
#ifdef SCOOP_TEST_BROTLI
    if (BrotliDecoderVersion() == 0) return 6;
#endif
    std::printf("HarfBuzz %s, PNG/JPEG/WebP and PDF passed\n", hb_version_string());
}
