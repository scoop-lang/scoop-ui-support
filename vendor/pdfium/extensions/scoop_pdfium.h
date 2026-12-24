#ifndef SCOOP_PDFIUM_EXTENSIONS_H_
#define SCOOP_PDFIUM_EXTENSIONS_H_

#include <stddef.h>
#include <stdint.h>

#include "fpdfview.h"

#ifdef __cplusplus
extern "C" {
#endif

// The caller owns all documents and serializes access. The signature handle
// is borrowed for the duration of the callback. Returning zero stops traversal.
typedef int (*scoop_pdfium_signature_visitor)(FPDF_SIGNATURE signature, void* context);

// Returns one after a complete traversal, zero on an invalid field tree or
// when the visitor stopped. Includes nested signature fields.
int scoop_pdfium_visit_signatures(FPDF_DOCUMENT document,
                                  scoop_pdfium_signature_visitor visitor,
                                  void* context);

// Add an invisible signature field to a private working document. The UTF-8
// reason has length bytes. Reserve capacity bytes in /Contents. Returns the
// new /V object number to be finalized by the writer, or zero on failure.
uint32_t scoop_pdfium_add_signature(FPDF_DOCUMENT document,
                                    const char* reason,
                                    size_t length,
                                    uint32_t capacity);

// Normalize destinations before a page edit. Use -1 for reordering, or a
// zero-based index to prune the page's fields and links before deleting it.
// The caller performs the actual page change.
int scoop_pdfium_prepare_page_change(FPDF_DOCUMENT document, int removed_index);

// Insert zero-based source pages into a different document at index at.
// Page edits return one on success. A failed edit may have updated the
// destination, so discard that working copy on failure.
int scoop_pdfium_import_pages(FPDF_DOCUMENT target,
                              FPDF_DOCUMENT source,
                              const int* indices,
                              size_t count,
                              int at);

#ifdef __cplusplus
}  // extern "C"
#endif

#endif  // SCOOP_PDFIUM_EXTENSIONS_H_
