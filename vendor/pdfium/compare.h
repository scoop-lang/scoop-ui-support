#pragma once

#include <compare>

// The platform libc++ on some SDKs implements the comparison categories
// without std::lexicographical_compare_three_way. Keep the same category,
// including unordered partial comparisons, for PDFium's two span iterators.
namespace scoop_pdfium {
template <class Left, class Right>
constexpr auto Compare(Left a, Left a_end, Right b, Right b_end) {
  using Category = decltype(*a <=> *b);
  for (; a != a_end && b != b_end; ++a, ++b) {
    if (const auto order = *a <=> *b; order != 0)
      return order;
  }
  if (a != a_end)
    return Category::greater;
  if (b != b_end)
    return Category::less;
  return Category::equivalent;
}
}  // namespace scoop_pdfium
