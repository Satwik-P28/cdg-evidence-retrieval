/**
 * This code is released under the
 * Apache License Version 2.0 http://www.apache.org/licenses/.
 *
 */

// Extracted from fast-pack/SIMDCompressionAndIntersection src/intersection.cpp
// commit b809f38b57fa65384166c7c1d83056395a1ff3e5, Git blob 66dd8f28adc30b690df67285d2c98d037f43e74b.
// Changes: removed unrelated algorithms and replaced original header with standard headers.
// Original function bodies below are unmodified. See LICENSE.
#include <cstddef>
#include <cstdint>
using std::size_t;
namespace SIMDCompressionLib {
/**
 * This is often called galloping or exponential search.
 *
 * Used by frogintersectioncardinality below
 *
 * Based on binary search...
 * Find the smallest integer larger than pos such
 * that array[pos]>= min.
 * If none can be found, return array.length.
 * From code by O. Kaser.
 */
static size_t __frogadvanceUntil(const uint32_t *array, const size_t pos,
                                 const size_t length, const size_t min) {
  size_t lower = pos + 1;

  // special handling for a possibly common sequential case
  if ((lower >= length) or (array[lower] >= min)) {
    return lower;
  }

  size_t spansize = 1; // could set larger
  // bootstrap an upper limit

  while ((lower + spansize < length) and (array[lower + spansize] < min))
    spansize *= 2;
  size_t upper = (lower + spansize < length) ? lower + spansize : length - 1;

  if (array[upper] < min) { // means array has no item >= min
    return length;
  }

  // we know that the next-smallest span was too small
  lower += (spansize / 2);

  // else begin binary search
  size_t mid = 0;
  while (lower + 1 != upper) {
    mid = (lower + upper) / 2;
    if (array[mid] == min) {
      return mid;
    } else if (array[mid] < min)
      lower = mid;
    else
      upper = mid;
  }
  return upper;
}

size_t onesidedgallopingintersection(const uint32_t *smallset,
                                     const size_t smalllength,
                                     const uint32_t *largeset,
                                     const size_t largelength, uint32_t *out) {
  if (largelength < smalllength)
    return onesidedgallopingintersection(largeset, largelength, smallset,
                                         smalllength, out);
  if (0 == smalllength)
    return 0;
  const uint32_t *const initout(out);
  size_t k1 = 0, k2 = 0;
  while (true) {
    if (largeset[k1] < smallset[k2]) {
      k1 = __frogadvanceUntil(largeset, k1, largelength, smallset[k2]);
      if (k1 == largelength)
        break;
    }
  midpoint:
    if (smallset[k2] < largeset[k1]) {
      ++k2;
      if (k2 == smalllength)
        break;
    } else {
      *out++ = smallset[k2];
      ++k2;
      if (k2 == smalllength)
        break;
      k1 = __frogadvanceUntil(largeset, k1, largelength, smallset[k2]);
      if (k1 == largelength)
        break;
      goto midpoint;
    }
  }
  return out - initout;
}

/**
 * Fast scalar scheme designed by N. Kurz.
 */
size_t scalar(const uint32_t *A, const size_t lenA, const uint32_t *B,
              const size_t lenB, uint32_t *out) {
  const uint32_t *const initout(out);
  if (lenA == 0 || lenB == 0)
    return 0;

  const uint32_t *endA = A + lenA;
  const uint32_t *endB = B + lenB;

  while (1) {
    while (*A < *B) {
    SKIP_FIRST_COMPARE:
      if (++A == endA)
        return (out - initout);
    }
    while (*A > *B) {
      if (++B == endB)
        return (out - initout);
    }
    if (*A == *B) {
      *out++ = *A;
      if (++A == endA || ++B == endB)
        return (out - initout);
    } else {
      goto SKIP_FIRST_COMPARE;
    }
  }

  return (out - initout); // NOTREACHED
}

}
