// Compiled as part of the pinned PDFium build. Normalize local navigation
// before page-tree edits, then copy the reachable page and form structures.
// All handles are borrowed. The caller serializes access and owns rollback.
#include "scoop_pdfium.h"

#include "core/fpdfapi/edit/cpdf_pageorganizer.h"
#include "core/fpdfapi/parser/cpdf_array.h"
#include "core/fpdfapi/parser/cpdf_dictionary.h"
#include "core/fpdfapi/parser/cpdf_document.h"
#include "core/fpdfapi/parser/cpdf_name.h"
#include "core/fpdfapi/parser/cpdf_number.h"
#include "core/fpdfapi/parser/cpdf_reference.h"
#include "core/fpdfapi/parser/cpdf_simple_parser.h"
#include "core/fpdfapi/parser/cpdf_string.h"
#include "core/fpdfapi/parser/cpdf_stream.h"
#include "core/fpdfapi/parser/fpdf_parser_utility.h"
#include "core/fpdfdoc/cpdf_dest.h"
#include "fpdfsdk/cpdfsdk_helpers.h"

#include <algorithm>
#include <map>
#include <set>
#include <vector>

namespace {

using Doc = CPDF_Document;
using Dict = CPDF_Dictionary;
using Array = CPDF_Array;
using Ref = CPDF_Reference;
using Node = RetainPtr<Dict>;
using Source = RetainPtr<const Dict>;
using Index = std::map<int, uint32_t>;

constexpr int kMaxDepth = 64;
constexpr size_t kMaxNodes = 100000;

void Link(Dict* node, const ByteString& key, Doc* doc, const Dict* target) {
  node->SetNewFor<Ref>(key, doc, target->GetObjNum());
}

// Resolve names and numeric page positions against the *old* page tree.
// Destinations in the result are explicit indirect page references, even
// when the source referred to a page later in the requested page order.
class Destinations {
 public:
  Destinations(Doc* source, Doc* target, const Index& pages)
      : source_(source), target_(target), pages_(pages) {}

  RetainPtr<Array> Resolve(const Dict* node, int self = -1,
                           uint32_t copy = 0) const {
    auto value = node->GetDirectObjectFor("Dest");
    if (!value) {
      auto action = node->GetDictFor("A");
      if (!action || action->GetNameFor("S") != "GoTo") return nullptr;
      value = action->GetDirectObjectFor("D");
    }
    auto dest = CPDF_Dest::Create(source_, value);
    const auto* from = dest.GetArray();
    if (!from || from->size() < 2 || from->size() > 6 ||
        !dest.GetZoomMode())
      return nullptr;
    const int index = dest.GetDestPageIndex(source_);
    auto found = pages_.find(index);
    if (found == pages_.end()) return nullptr;

    auto result = target_->New<Array>();
    result->AppendNew<Ref>(target_, index == self ? copy : found->second);
    for (size_t i = 1; i < from->size(); ++i) {
      auto param = from->GetDirectObjectAt(i);
      if (!param || (i == 1 ? !param->IsName()
                            : !param->IsNumber() && !param->IsNull()))
        return nullptr;
      result->Append(param->Clone());
    }
    return result;
  }

  void Normalize(Dict* node) const {
    auto action = node->GetDictFor("A");
    const bool go_to = action && action->GetNameFor("S") == "GoTo";
    if (!go_to && !node->KeyExist("Dest")) return;
    auto result = Resolve(node);
    if (go_to) node->RemoveFor("A");
    node->SetFor("Dest", result);
  }

  bool NormalizeOutlines(Node first, int depth = 0) {
    if (depth > kMaxDepth) return false;
    for (auto current = first; current; current = current->GetMutableDictFor("Next")) {
      if (!seen_.insert(current.Get()).second || seen_.size() > kMaxNodes)
        return false;
      Normalize(current.Get());
      if (!NormalizeOutlines(current->GetMutableDictFor("First"), depth + 1))
        return false;
    }
    return true;
  }

 private:
  Doc* source_;
  Doc* target_;
  const Index& pages_;
  std::set<const Dict*> seen_;
};

// Button export values are positional. Keep /Opt aligned with surviving
// children, and clear a selection whose sole control was removed.
void TrimButton(Dict* field, const std::vector<size_t>& selected, size_t original) {
  if (field->GetNameFor("FT") != "Btn" || (field->GetIntegerFor("Ff") & (1 << 16)))
    return;
  auto kids = field->GetArrayFor("Kids");
  auto options = field->GetArrayFor("Opt");
  if (options && options->size() == original) {
    auto subset = field->SetNewFor<Array>("Opt");
    for (size_t i : selected) {
      auto item = options->GetObjectAt(i);
      if (item) subset->Append(item->Clone());
    }
  }
  if (!kids || !field->KeyExist("V")) return;
  for (size_t i = 0; i < kids->size(); ++i) {
    auto child = kids->GetDictAt(i);
    if (child && child->KeyExist("AS") && child->GetNameFor("AS") != "Off")
      return;
  }
  field->SetNewFor<CPDF_Name>("V", "Off");
}

// Deleting a page must also detach its widgets from /Fields and /Kids.
// Retain a field with other live controls or with no page widget at all.
bool PruneFields(Array* fields, const std::set<const Dict*>& removed,
                 std::set<const Dict*>& seen, int depth) {
  if (!fields || fields->size() > kMaxNodes || depth > kMaxDepth) return false;
  for (size_t i = fields->size(); i > 0; --i) {
    auto field = fields->GetMutableDictAt(i - 1);
    if (!field || !seen.insert(field.Get()).second || seen.size() > kMaxNodes)
      return false;
    auto kids = field->GetMutableArrayFor("Kids");
    bool drop = removed.contains(field.Get());
    if (kids && kids->size() > 0) {
      if (kids->size() > kMaxNodes) return false;
      std::map<const Dict*, size_t> positions;
      for (size_t j = 0; j < kids->size(); ++j)
        positions.emplace(kids->GetDictAt(j).Get(), j);
      if (!PruneFields(kids.Get(), removed, seen, depth + 1)) return false;
      drop = kids->size() == 0;
      if (!drop && positions.size() != kids->size()) {
        std::vector<size_t> retained;
        for (size_t j = 0; j < kids->size(); ++j)
          retained.push_back(positions[kids->GetDictAt(j).Get()]);
        TrimButton(field.Get(), retained, positions.size());
      }
    }
    if (drop) fields->RemoveAt(i - 1);
  }
  return true;
}

bool Prepare(Doc* doc, int removed_index) {
  if (!doc || !doc->GetRoot()) return false;
  const int count = doc->GetPageCount();
  if (removed_index < -1 || removed_index >= count) return false;
  auto root = doc->GetMutableRoot();
  auto form = root->GetMutableDictFor("AcroForm");
  if (form && form->KeyExist("XFA")) return false;
  Index pages;
  for (int i = 0; i < count; ++i) {
    auto page = doc->GetPageDictionary(i);
    if (!page || !page->GetObjNum()) return false;
    if (i != removed_index) pages.emplace(i, page->GetObjNum());
  }
  Destinations nav(doc, doc, pages);
  auto outline = root->GetMutableDictFor("Outlines");
  if (outline && !nav.NormalizeOutlines(outline->GetMutableDictFor("First")))
    return false;
  std::set<const Dict*> removed;
  for (int i = 0; i < count; ++i) {
    auto page = doc->GetMutablePageDictionary(i);
    auto annots = page->GetMutableArrayFor("Annots");
    if (!annots) continue;
    if (annots->size() > kMaxNodes) return false;
    for (size_t j = 0; j < annots->size(); ++j) {
      auto annot = annots->GetMutableDictAt(j);
      if (!annot) continue;
      if (i == removed_index) {
        if (annot->GetNameFor("Subtype") == "Widget") removed.insert(annot.Get());
      } else {
        nav.Normalize(annot.Get());
      }
    }
  }
  if (!form || removed.empty()) return true;
  auto fields = form->GetMutableArrayFor("Fields");
  std::set<const Dict*> seen;
  return !fields || PruneFields(fields.Get(), removed, seen, 0);
}

struct Page {
  int source_index;
  int occurrence;
  Source source;
  Node target;
};

// Reuse PDFium's document initialization and page inheritance rules.
// Field identity and local navigation are rebuilt over the selected pages.
class Importer : public CPDF_PageOrganizer {
 public:
  Importer(Doc* target, Doc* source)
      : CPDF_PageOrganizer(target, source), nav_(source, target, pages_) {}

  bool Run(const int* indices, size_t count, int at) {
    if (!Init() || !Prepare(dest(), -1)) return false;
    auto source_form = src()->GetRoot()->GetDictFor("AcroForm");
    if (source_form && source_form->KeyExist("XFA")) return false;
    // Allocate all pages before resolving references. Repeated source pages
    // get independent controls; cross-page links use the first occurrence.
    std::map<int, int> copies;
    std::vector<Page> pending;
    for (size_t i = 0; i < count; ++i) {
      const int index = indices[i];
      auto original = src()->GetPageDictionary(index);
      if (!original || !original->GetObjNum()) return false;
      auto target = dest()->CreateNewPage(at++);
      if (!target) return false;
      if (pages_.emplace(index, target->GetObjNum()).second)
        references_.emplace(original->GetObjNum(), target->GetObjNum());
      pending.push_back({index, copies[index]++, original, target});
    }
    for (const auto& page : pending) {
      if (!CopyPage(page) || !CopyAnnotations(page)) return false;
    }
    return FinishForms() && CopyOutlines();
  }

 private:
  // UpdateReference() in this PDFium revision skips every Parent, Prev and
  // First key and may silently drop unresolved resources. Here only the page
  // tree's new Parent belongs to the target already. Bind every other edge,
  // including nested resource references, before releasing the source.
  bool Bind(RetainPtr<CPDF_Object> object, int depth = 0) {
    if (!object || depth > kMaxDepth) return false;
    if (auto* ref = object->AsMutableReference()) {
      const uint32_t old_number = ref->GetRefObjNum();
      auto mapped = references_.find(old_number);
      if (mapped != references_.end()) {
        ref->SetRef(dest(), mapped->second);
        return true;
      }
      auto direct = ref->GetDirect();
      if (!direct || direct->IsReference() || references_.size() >= kMaxNodes)
        return false;
      if (auto* dict = direct->AsDictionary()) {
        auto type = dict->GetNameFor("Type");
        if (type == "Page" || type == "Pages" || type == "Catalog" ||
            type == "Sig" || dict->GetNameFor("FT") == "Sig")
          return false;
      }
      auto clone = direct->Clone();
      if (!clone || clone->GetObjNum()) return false;
      const uint32_t number = dest()->AddIndirectObject(clone);
      references_.emplace(old_number, number);
      ref->SetRef(dest(), number);
      return Bind(clone, depth + 1);
    }
    if (auto* dict = object->AsMutableDictionary()) {
      CPDF_DictionaryLocker lock(dict);
      for (const auto& entry : lock) {
        if (!Bind(entry.second, depth + 1)) return false;
      }
    } else if (auto* array = object->AsMutableArray()) {
      for (size_t i = 0; i < array->size(); ++i) {
        if (!Bind(array->GetMutableObjectAt(i), depth + 1)) return false;
      }
    } else if (auto* stream = object->AsMutableStream()) {
      return Bind(stream->GetMutableDict(), depth + 1);
    }
    return true;
  }

  bool CopyPage(const Page& page) {
    // Parent and Type are supplied by CreateNewPage. Catalog-level actions,
    // page structure-tree indices and article threads are not portable.
    CPDF_DictionaryLocker lock(page.source);
    for (const auto& [key, value] : lock) {
      if (key == "Parent" || key == "Type" || key == "Annots" || key == "AA" ||
          key == "StructParents" || key == "B" || key == "PresSteps")
        continue;
      page.target->SetFor(key, value->Clone());
    }
    if (!CopyInheritable(page.target, page.source, "MediaBox")) {
      auto crop = PageDictGetInheritableTag(page.source, "CropBox");
      if (crop) page.target->SetFor("MediaBox", crop->Clone());
      else page.target->SetRectFor("MediaBox", CFX_FloatRect(0, 0, 612, 792));
    }
    if (!CopyInheritable(page.target, page.source, "Resources"))
      page.target->SetNewFor<Dict>("Resources");
    CopyInheritable(page.target, page.source, "CropBox");
    CopyInheritable(page.target, page.source, "Rotate");
    CPDF_DictionaryLocker copied(page.target);
    for (const auto& [key, value] : copied) {
      if (key != "Parent" && !Bind(value)) return false;
    }
    return true;
  }

bool InitForm() {
    if (target_fields_) return true;
    auto root = dest()->GetMutableRoot();
    if (root->KeyExist("AcroForm") && !root->GetDictFor("AcroForm")) return false;
    auto form = root->GetOrCreateDictFor("AcroForm");
    if (form->KeyExist("Fields") && !form->GetArrayFor("Fields")) return false;
    target_fields_ = form->GetOrCreateArrayFor("Fields");
    if (target_fields_->size() > kMaxNodes) return false;
    for (size_t i = 0; i < target_fields_->size(); ++i) {
      auto field = target_fields_->GetDictAt(i);
      if (!field) return false;
      root_names_.insert(field->GetUnicodeTextFor("T"));
    }
    auto original = src()->GetRoot()->GetDictFor("AcroForm");
    if (!original) return true;
    auto resources = original->GetDictFor("DR");
    auto fonts = resources ? resources->GetDictFor("Font") : nullptr;
    if (fonts) {
      auto dest_fonts = form->GetOrCreateDictFor("DR")->GetOrCreateDictFor("Font");
      CPDF_DictionaryLocker lock(fonts);
      int serial = 0;
      for (const auto& [name, value] : lock) {
        ByteString alias = name;
        while (dest_fonts->KeyExist(alias.AsStringView())) {
          if (++serial > static_cast<int>(kMaxNodes)) return false;
          alias = "ScoopFont" + ByteString::FormatInteger(serial);
        }
        if (name != alias) renamed_fonts_[name] = alias;
        auto font = value->Clone();
        if (!Bind(font)) return false;
        dest_fonts->SetFor(alias, font);
      }
    }
    default_appearance_ = RewriteAppearance(original->GetByteStringFor("DA"));
    if (!default_appearance_.IsEmpty() && !form->KeyExist("DA"))
      form->SetNewFor<CPDF_String>("DA", default_appearance_);
    return true;
  }

  // Font names in /DA are names in the document-wide AcroForm /DR.
  // Tokenize to avoid rewriting matching substrings in strings or comments.
  ByteString RewriteAppearance(const ByteString& original) const {
    if (renamed_fonts_.empty()) return original;
    CPDF_SimpleParser parser(original.AsStringView().unsigned_span());
    ByteString result;
    while (true) {
      auto word = parser.GetWord();
      if (word.IsEmpty()) break;
      if (word[0] == '/') {
        auto found = renamed_fonts_.find(PDF_NameDecode(word.Substr(1)));
        if (found != renamed_fonts_.end()) {
          result += "/";
          result += found->second;
          result += " ";
          continue;
        }
      }
      result += word;
      result += " ";
    }
    return result;
  }

  bool CopyProperties(Source from, Node to) {
    CPDF_DictionaryLocker lock(from);
    for (const auto& [key, value] : lock) {
      // Rebuild all structural edges below. Never transplant page actions,
      // submit/reset actions, scripts or certificate dictionaries.
      if (key == "P" || key == "Parent" || key == "Kids" || key == "Popup" ||
          key == "IRT" || key == "A" || key == "AA" || key == "Dest" ||
          key == "StructParent" || key == "Lock" || key == "SV")
        continue;
      if (key == "DA") {
        to->SetNewFor<CPDF_String>("DA", RewriteAppearance(from->GetByteStringFor("DA")));
      } else {
        to->SetFor(key, value->Clone());
      }
    }
    return Bind(to);
  }

  Node FormField(Source from, int copy, int depth) {
    if (depth > kMaxDepth || fields_.size() >= kMaxNodes) return nullptr;
    const auto key = std::make_pair(from.Get(), copy);
    auto found = fields_.find(key);
    if (found != fields_.end()) return found->second;
    auto node = dest()->NewIndirect<Dict>();
    if (!CopyProperties(from, node)) return nullptr;
    auto parent = from->GetDictFor("Parent");
    if (parent) {
      auto group = FormField(parent, copy, depth + 1);
      if (!group) return nullptr;
      Link(node.Get(), "Parent", dest(), group.Get());
      // FinishForms constructs /Kids once all selected widgets are known.
    } else {
      auto name = node->GetUnicodeTextFor("T");
      if (name.IsEmpty() || !root_names_.insert(name).second) {
        if (name.IsEmpty()) name = L"Field";
        WideString candidate;
        do {
          if (++field_serial_ > static_cast<int>(kMaxNodes)) return nullptr;
          candidate = name + L" (" + WideString::FormatInteger(field_serial_) + L")";
        } while (!root_names_.insert(candidate).second);
        node->SetNewFor<CPDF_String>("T", candidate.AsStringView());
      }
      if (!default_appearance_.IsEmpty() && !node->KeyExist("DA"))
        node->SetNewFor<CPDF_String>("DA", default_appearance_);
      target_fields_->AppendNew<Ref>(dest(), node->GetObjNum());
    }
    fields_.emplace(key, node);
    return node;
  }

  bool FinishForms() {
    // A reversed page selection must not reverse the order of a radio group.
    for (const auto& [key, node] : fields_) {
      auto children = key.first->GetArrayFor("Kids");
      if (!children || !children->size()) continue;
      if (children->size() > kMaxNodes) return false;
      auto kids = node->SetNewFor<Array>("Kids");
      std::vector<size_t> retained;
      for (size_t i = 0; i < children->size(); ++i) {
        auto child = children->GetDictAt(i);
        auto found = fields_.find({child.Get(), key.second});
        if (found == fields_.end()) continue;
        kids->AppendNew<Ref>(dest(), found->second->GetObjNum());
        retained.push_back(i);
      }
      if (retained.empty()) return false;
      if (retained.size() != children->size())
        TrimButton(node.Get(), retained, children->size());
    }
    return true;
  }

  bool CopyAnnotations(const Page& page) {
    auto source = page.source->GetArrayFor("Annots");
    if (!source) return true;
    if (source->size() > kMaxNodes) return false;
    auto target = page.target->SetNewFor<Array>("Annots");
    std::map<const Dict*, Node> local;
    for (size_t i = 0; i < source->size(); ++i) {
      auto from = source->GetDictAt(i);
      if (!from) return false;
      Node to;
      if (from->GetNameFor("Subtype") == "Widget") {
        int depth = 0;
        bool signature = false;
        for (auto p = from; p; p = p->GetDictFor("Parent")) {
          if (++depth > kMaxDepth) return false;
          if (p->GetNameFor("FT") == "Sig") signature = true;
        }
        // A signature binds an original byte range and cannot be copied.
        if (signature) continue;
        if (!InitForm()) return false;
        to = FormField(from, page.occurrence, 0);
        if (!to) return false;
      } else {
        to = dest()->NewIndirect<Dict>();
        if (!CopyProperties(from, to)) return false;
      }
      Link(to.Get(), "P", dest(), page.target.Get());
      auto dest_array = nav_.Resolve(from.Get(), page.source_index,
                                     page.target->GetObjNum());
      if (dest_array) {
        to->SetFor("Dest", dest_array);
      } else if (from->GetNameFor("Subtype") == "Link") {
        auto action = from->GetDictFor("A");
        if (action && action->GetNameFor("S") == "URI") {
          auto uri = to->SetNewFor<Dict>("A");
          uri->SetNewFor<CPDF_Name>("S", "URI");
          uri->SetNewFor<CPDF_String>("URI", action->GetByteStringFor("URI"));
        }
      }
      target->AppendNew<Ref>(dest(), to->GetObjNum());
      local.emplace(from.Get(), to);
    }
    for (const auto& [from, to] : local) {
      for (auto key : {"Parent", "Popup", "IRT"}) {
        if (ByteStringView(key) == "Parent" && from->GetNameFor("Subtype") != "Popup")
          continue;
        auto linked = from->GetDictFor(ByteStringView(key));
        auto found = local.find(linked.Get());
        if (found != local.end()) Link(to.Get(), key, dest(), found->second.Get());
      }
    }
    return true;
  }

bool CopyOutlineLevel(Source first, Node parent, int depth, int& visible) {
    if (depth > kMaxDepth) return false;
    auto tail = parent->GetMutableDictFor("Last");
    if (tail && !tail->GetObjNum()) return false;
    for (auto current = first; current; current = current->GetDictFor("Next")) {
      if (!outlines_.insert(current.Get()).second || outlines_.size() > kMaxNodes)
        return false;
      auto jump = nav_.Resolve(current.Get());
      auto children = current->GetDictFor("First");
      if (!jump && !children) continue;
      auto item = dest()->NewIndirect<Dict>();
      int descendants = 0;
      if (children && !CopyOutlineLevel(children, item, depth + 1, descendants))
        return false;
      if (!jump && !descendants) continue;
      if (jump) item->SetFor("Dest", jump);
      auto title = current->GetUnicodeTextFor("Title");
      item->SetNewFor<CPDF_String>("Title", title.AsStringView());
      if (current->KeyExist("F"))
        item->SetNewFor<CPDF_Number>("F", current->GetIntegerFor("F"));
      const bool open = current->GetIntegerFor("Count") >= 0;
      if (descendants)
        item->SetNewFor<CPDF_Number>("Count", open ? descendants : -descendants);
      Link(item.Get(), "Parent", dest(), parent.Get());
      if (tail) {
        Link(tail.Get(), "Next", dest(), item.Get());
        Link(item.Get(), "Prev", dest(), tail.Get());
      } else {
        Link(parent.Get(), "First", dest(), item.Get());
      }
      Link(parent.Get(), "Last", dest(), item.Get());
      tail = item;
      visible += 1 + (open ? descendants : 0);
    }
    return true;
  }

  bool CopyOutlines() {
    auto source = src()->GetRoot()->GetDictFor("Outlines");
    auto first = source ? source->GetDictFor("First") : nullptr;
    if (!first) return true;
    auto root = dest()->GetMutableRoot();
    auto outline = root->GetOrCreateDictFor("Outlines");
    if (!outline->GetObjNum()) root->ConvertToIndirectObjectFor("Outlines", dest());
    if (!outline->GetObjNum() || (outline->KeyExist("First") && !outline->GetDictFor("Last")))
      return false;
    outline->SetNewFor<CPDF_Name>("Type", "Outlines");
    int visible = 0;
    if (!CopyOutlineLevel(first, outline, 0, visible)) return false;
    const int count = outline->GetIntegerFor("Count");
    if (count < 0 || count > INT32_MAX - visible) return false;
    outline->SetNewFor<CPDF_Number>("Count", count + visible);
    return true;
  }

  Index pages_;
  std::map<uint32_t, uint32_t> references_;
  Destinations nav_;
  RetainPtr<Array> target_fields_;
  ByteString default_appearance_;
  std::map<ByteString, ByteString> renamed_fonts_;
  std::map<std::pair<const Dict*, int>, Node> fields_;
  std::set<WideString> root_names_;
  int field_serial_ = 1;
  std::set<const Dict*> outlines_;
};

}  // namespace

extern "C" int scoop_pdfium_prepare_page_change(FPDF_DOCUMENT handle,
                                                int removed_index) {
  return Prepare(CPDFDocumentFromFPDFDocument(handle), removed_index);
}

extern "C" int scoop_pdfium_import_pages(FPDF_DOCUMENT target, FPDF_DOCUMENT source,
                                         const int* indices, size_t count, int at) {
  auto* to = CPDFDocumentFromFPDFDocument(target);
  auto* from = CPDFDocumentFromFPDFDocument(source);
  if (!from || !to || from == to || !indices || !count || !from->GetRoot() ||
      at < 0 || at > to->GetPageCount() ||
      count > static_cast<size_t>(INT32_MAX - to->GetPageCount()))
    return 0;
  const int pages = from->GetPageCount();
  for (size_t i = 0; i < count; ++i) {
    if (indices[i] < 0 || indices[i] >= pages) return 0;
  }
  return Importer(to, from).Run(indices, count, at);
}
