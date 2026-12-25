/* Link and exercise the same PDFium C entry points as the reader. */
#include <assert.h>
#include <stdio.h>

#include <fpdf_edit.h>
#include <fpdf_text.h>
#if defined(__ANDROID__)
#include <fpdf_sysfontinfo.h>
#endif
#include <scoop_pdfium.h>
#include <fpdfview.h>

/* One 64 x 48 pt page, a red square and the word Scoop. Offsets count LF bytes. */
static const char input[] =
    "%PDF-1.4\n"
    "1 0 obj\n"
    "<< /Type /Catalog /Pages 2 0 R >>\n"
    "endobj\n"
    "2 0 obj\n"
    "<< /Type /Pages /Count 1 /Kids [3 0 R] >>\n"
    "endobj\n"
    "3 0 obj\n"
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 64 48] /Contents 4 0 R\n"
    "/Resources << /Font << /F1 5 0 R >> >> >>\n"
    "endobj\n"
    "4 0 obj\n"
    "<< /Length 57 >>\n"
    "stream\n"
    "1 0 0 rg 4 4 8 8 re f\n"
    "BT /F1 10 Tf 5 30 Td (Scoop) Tj ET\n"
    "endstream\n"
    "endobj\n"
    "5 0 obj\n"
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\n"
    "endobj\n"
    "xref\n"
    "0 6\n"
    "0000000000 65535 f \n"
    "0000000009 00000 n \n"
    "0000000058 00000 n \n"
    "0000000115 00000 n \n"
    "0000000239 00000 n \n"
    "0000000345 00000 n \n"
    "trailer\n"
    "<< /Root 1 0 R /Size 6 >>\n"
    "startxref\n"
    "415\n"
    "%%EOF\n";

static int count_signature(FPDF_SIGNATURE signature, void* context) {
    assert(signature);
    (*(int*)context)++;
    return 1;
}

int main(void) {
    FPDF_InitLibrary();
#if defined(__ANDROID__)
    FPDF_SYSFONTINFO* fonts = FPDF_GetDefaultSystemFontInfo();
    assert(fonts);
    FPDF_SetSystemFontInfo(fonts);
#endif
    FPDF_DOCUMENT doc = FPDF_LoadMemDocument64(input, sizeof(input) - 1, NULL);
    assert(doc && FPDF_GetPageCount(doc) == 1);
    FPDF_PAGE page = FPDF_LoadPage(doc, 0);
    assert(page && FPDF_GetPageWidthF(page) == 64 && FPDF_GetPageHeightF(page) == 48);
    FPDF_TEXTPAGE text = FPDFText_LoadPage(page);
    assert(text && FPDFText_CountChars(text) == 5);
    for (int i = 0; i < 5; i++) {
        assert(FPDFText_GetUnicode(text, i) == (unsigned int)"Scoop"[i]);
    }
    double left, right, bottom, top;
    assert(FPDFText_GetCharBox(text, 0, &left, &right, &bottom, &top));
    assert(right > left && top > bottom);
    FPDFText_ClosePage(text);

    enum { stride = 64 * 4 + 16 };
    unsigned char pixels[48 * stride] = {0};
    FPDF_BITMAP bitmap = FPDFBitmap_CreateEx(64, 48, FPDFBitmap_BGRA, pixels, stride);
    assert(bitmap);
    FPDFBitmap_FillRect(bitmap, 0, 0, 64, 48, 0xffffffff);
    const FS_MATRIX matrix = {1, 0, 0, 1, 0, 0};
    const FS_RECTF clip = {0, 0, 64, 48};
    FPDF_RenderPageBitmapWithMatrix(bitmap, page, &matrix, &clip, 0);
    const unsigned char* red = pixels + 40 * stride + 8 * 4;
    assert(red[0] == 0 && red[1] == 0 && red[2] == 255 && red[3] == 255);
    FPDFBitmap_Destroy(bitmap);
    FPDF_ClosePage(page);
    FPDF_DOCUMENT copy = FPDF_CreateNewDocument();
    const int index = 0;
    assert(copy && scoop_pdfium_import_pages(copy, doc, &index, 1, 0));
    assert(FPDF_GetPageCount(copy) == 1);
    assert(scoop_pdfium_prepare_page_change(copy, -1));
    FPDF_CloseDocument(copy);

    int signatures = 0;
    assert(scoop_pdfium_add_signature(doc, "SDK", 3, 1024));
    assert(scoop_pdfium_visit_signatures(doc, count_signature, &signatures));
    assert(signatures == 1);
    FPDF_CloseDocument(doc);
#if defined(__ANDROID__)
    FPDF_BOOL exact = 0;
    void* face = fonts->MapFont(fonts, 400, 0, 0, 0, "Arial", &exact);
    assert(face && fonts->GetFontData(fonts, face, 0, NULL, 0) > 0);
    fonts->DeleteFont(fonts, face);
    FPDF_SetSystemFontInfo(NULL);
    FPDF_FreeDefaultSystemFontInfo(fonts);
#endif
    FPDF_DestroyLibrary();
    puts("PDFium C SDK: load, text, rendering, import and signature field passed");
    return 0;
}
