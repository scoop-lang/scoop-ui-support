// Built against the locked PDFium revision. Keep parsing and object ownership
// in PDFium. No private C++ types or crypto providers cross this boundary.
#include "scoop_pdfium.h"

#include "core/fpdfapi/parser/cpdf_array.h"
#include "core/fpdfapi/parser/cpdf_dictionary.h"
#include "core/fpdfapi/parser/cpdf_document.h"
#include "core/fpdfapi/parser/cpdf_name.h"
#include "core/fpdfapi/parser/cpdf_number.h"
#include "core/fpdfapi/parser/cpdf_parser.h"
#include "core/fpdfapi/parser/cpdf_reference.h"
#include "core/fpdfapi/parser/cpdf_string.h"
#include "fpdfsdk/cpdfsdk_helpers.h"

#include <set>
#include <vector>

namespace {
using Dict = CPDF_Dictionary;
using Visitor = scoop_pdfium_signature_visitor;

// PDFium's public iterator only sees top-level fields. Nested fields can
// inherit FT. Report each signed value once, including a parent with widgets.
bool Visit(const CPDF_Array* fields, bool signature, int depth,
           std::set<const Dict*>& seen, Visitor callback, void* context) {
  if (!fields) return true;
  if (depth > 64 || fields->size() > 100000) return false;
  for (size_t i = 0; i < fields->size(); ++i) {
    auto field = fields->GetDictAt(i);
    if (!field || !seen.insert(field.Get()).second || seen.size() > 100000)
      return false;
    const bool sig = field->KeyExist("FT") ? field->GetNameFor("FT") == "Sig"
                                          : signature;
    if (sig && field->GetDictFor("V") &&
        !callback(FPDFSignatureFromCPDFDictionary(field.Get()), context))
      return false;
    if (!Visit(field->GetArrayFor("Kids").Get(), sig, depth + 1, seen, callback,
               context))
      return false;
  }
  return true;
}
}  // namespace

// The borrowed handle is valid during the visitor only.
extern "C" int scoop_pdfium_visit_signatures(FPDF_DOCUMENT handle,
                                               Visitor callback, void* context) {
  auto* doc = CPDFDocumentFromFPDFDocument(handle);
  if (!doc || !doc->GetRoot() || !callback) return 0;
  auto form = doc->GetRoot()->GetDictFor("AcroForm");
  if (!form) return !doc->GetRoot()->KeyExist("AcroForm");
  auto fields = form->GetArrayFor("Fields");
  std::set<const Dict*> seen;
  return fields && Visit(fields.Get(), false, 0, seen, callback, context);
}

// Adds a new invisible approval field to a disposable, private document.
// Return its /V object number so the caller can patch this object alone
// after incremental serialization. Zero means that signing is unsupported.
extern "C" uint32_t scoop_pdfium_add_signature(FPDF_DOCUMENT handle,
                                                const char* reason,
                                                size_t length,
                                                uint32_t capacity) {
  auto* doc = CPDFDocumentFromFPDFDocument(handle);
  if (!doc || !doc->GetParser() || doc->GetParser()->GetEncryptDict() ||
      !doc->GetParser()->GetLastXRefOffset() || !reason || length > 16384 ||
      capacity < 1024 || capacity > 1048576)
    return 0;
  auto root = doc->GetMutableRoot();
  auto page = doc->GetMutablePageDictionary(0);
  if (!root || !page || !page->GetObjNum() ||
      (root->KeyExist("AcroForm") && !root->GetDictFor("AcroForm")) ||
      (page->KeyExist("Annots") && !page->GetArrayFor("Annots")))
    return 0;
  // Adding a field changes the form structure. Never silently invalidate
  // certification permissions or replace an XFA form.
  auto perms = root->GetDictFor("Perms");
  if (perms && perms->KeyExist("DocMDP")) return 0;
  auto form = root->GetOrCreateDictFor("AcroForm");
  if (form->KeyExist("XFA") ||
      (form->KeyExist("Fields") && !form->GetArrayFor("Fields")))
    return 0;
  auto fields = form->GetOrCreateArrayFor("Fields");
  auto annots = page->GetOrCreateArrayFor("Annots");
  if (fields == annots || fields->size() > 100000) return 0;
  auto field = doc->NewIndirect<Dict>();
  auto value = doc->NewIndirect<Dict>();
  ByteString name = "ScoopSignature" + ByteString::FormatInteger(field->GetObjNum());
  for (size_t i = 0; i < fields->size(); ++i) {
    auto existing = fields->GetDictAt(i);
    if (!existing || existing->GetByteStringFor("T") == name) return 0;
  }
  field->SetNewFor<CPDF_Name>("Type", "Annot");
  field->SetNewFor<CPDF_Name>("Subtype", "Widget");
  field->SetNewFor<CPDF_Name>("FT", "Sig");
  field->SetNewFor<CPDF_String>("T", name);
  field->SetNewFor<CPDF_Number>("F", 132);
  field->SetNewFor<CPDF_Reference>("P", doc, page->GetObjNum());
  field->SetNewFor<CPDF_Reference>("V", doc, value->GetObjNum());
  auto rect = field->SetNewFor<CPDF_Array>("Rect");
  for (int i = 0; i < 4; ++i) rect->AppendNew<CPDF_Number>(0);
  fields->AppendNew<CPDF_Reference>(doc, field->GetObjNum());
  annots->AppendNew<CPDF_Reference>(doc, field->GetObjNum());
  form->SetNewFor<CPDF_Number>("SigFlags", form->GetIntegerFor("SigFlags") | 3);

  value->SetNewFor<CPDF_Name>("Type", "Sig");
  value->SetNewFor<CPDF_Name>("Filter", "Adobe.PPKLite");
  value->SetNewFor<CPDF_Name>("SubFilter", "adbe.pkcs7.detached");
  if (length) {
    auto text = WideString::FromUTF8(ByteStringView(reason, length));
    value->SetNewFor<CPDF_String>("Reason", text.AsStringView());
  }
  auto range = value->SetNewFor<CPDF_Array>("ByteRange");
  for (int word : {0, 1000000001, 1000000002, 1000000003})
    range->AppendNew<CPDF_Number>(word);
  const std::vector<uint8_t> bytes(capacity, 0);
  value->SetNewFor<CPDF_String>("Contents", pdfium::span(bytes),
                                CPDF_String::DataType::kIsHex);
  return value->GetObjNum();
}
