// Match Abseil's non-sampling code path. Linking the full hashtablez
// instrumentation would pull in threads, clocks and stack unwinding even
// though this build explicitly disables tracking in hashtablez_sampler.h.
#include "absl/container/internal/hashtablez_sampler.h"

#ifdef ABSL_INTERNAL_HASHTABLEZ_SAMPLE
#error The SDK requires the non-sampling Abseil configuration.
#endif

namespace absl {
ABSL_NAMESPACE_BEGIN
namespace container_internal {
HashtablezInfoHandle ForcedTrySample(const HashtableTypeInfo&) {
  return HashtablezInfoHandle{nullptr};
}
}  // namespace container_internal
ABSL_NAMESPACE_END
}  // namespace absl
