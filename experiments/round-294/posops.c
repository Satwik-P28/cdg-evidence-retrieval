/* R294: compiled intersection kernels for the positional cursor baseline.
 *
 * Linked into a shared object and called through ctypes.  The Python control in
 * positional.py implements the identical algorithm so a compiled-vs-Python gap
 * cannot be mistaken for an index improvement.
 */
#include <stdint.h>
#include <stdlib.h>

/* binary search: first index with a[idx] >= target */
static int lower_bound(const int32_t *a, int n, int32_t target) {
    int lo = 0, hi = n;
    while (lo < hi) {
        int mid = lo + ((hi - lo) >> 1);
        if (a[mid] < target) lo = mid + 1; else hi = mid;
    }
    return lo;
}

/* galloping from the previous matched index */
static int gallop(const int32_t *a, int n, int from, int32_t target) {
    int step = 1, lo = from;
    if (lo >= n || a[lo] >= target) return lo;
    while (lo + step < n && a[lo + step] < target) {
        lo += step;
        step <<= 1;
    }
    {
        /* hi is exclusive: n, never n-1, otherwise a match in the last slot is
         * unreachable (the Python control used bisect_left(..., hi=n)). */
        int hi = lo + step < n ? lo + step : n;
        while (lo < hi) {
            int mid = lo + ((hi - lo) >> 1);
            if (a[mid] < target) lo = mid + 1; else hi = mid;
        }
    }
    return lo;
}

/* count exact phrase occurrences from k sorted position lists (overlaps kept)
 *
 * ``cursor`` must be indexed per list j: list j-1's matched index says nothing
 * about list j.  Sharing one cursor across j silently drops every match whose
 * second offset is past the previous list's cursor (the Python control keeps
 * cursors[j] and disagreed on 67/3000 random cases). */
int cdg_count_gallop(const int32_t **lists, const int *lens, int k) {
    int i, j, n = 0;
    int *cursor;
    if (k < 1 || lens[0] == 0) return 0;
    cursor = (int *)calloc((size_t)k, sizeof(int));
    if (!cursor) return -1;
    for (i = 0; i < lens[0]; ++i) {
        int32_t p = lists[0][i];
        int ok = 1;
        for (j = 1; j < k; ++j) {
            int32_t target = p + j;
            int idx = gallop(lists[j], lens[j], cursor[j], target);
            if (idx >= lens[j] || lists[j][idx] != target) { ok = 0; break; }
            cursor[j] = idx;
        }
        n += ok;
    }
    free(cursor);
    return n;
}

/* shifted two-pointer merge: each list carries its own cursor */
int cdg_count_two_pointer(const int32_t **lists, const int *lens, int k) {
    int n = 0, i, j;
    if (k < 1 || lens[0] == 0) return 0;
    int *cur = (int *)calloc((size_t)k, sizeof(int));
    if (!cur) return -1;
    for (i = 0; i < lens[0]; ++i) {
        int32_t base = lists[0][i];
        int ok = 1;
        cur[0] = i;
        for (j = 1; j < k; ++j) {
            int32_t target = base + j;
            int c = cur[j];
            while (c < lens[j] && lists[j][c] < target) ++c;
            cur[j] = c;
            if (c >= lens[j] || lists[j][c] != target) { ok = 0; break; }
        }
        n += ok;
    }
    free(cur);
    return n;
}

/* naive nested scan, the compiled analogue of a SQL positional self-join */
long long cdg_count_naive(const int32_t **lists, const int *lens, int k) {
    long long n = 0;
    int i, j, a;
    if (k < 1) return 0;
    for (i = 0; i < lens[0]; ++i) {
        int32_t base = lists[0][i];
        int ok = 1;
        for (j = 1; j < k && ok; ++j) {
            int32_t target = base + j;
            ok = 0;
            for (a = 0; a < lens[j]; ++a) if (lists[j][a] == target) { ok = 1; break; }
        }
        n += ok;
    }
    return n;
}

/* adaptive: per list, gallop when it is much longer than the driving list,
 * otherwise advance a two-pointer cursor.  This is the same rule as the Python
 * control, so a compiled/Python difference can only be a defect. */
int cdg_count_adaptive(const int32_t **lists, const int *lens, int k) {
    int i, j, n = 0, *cursor;
    if (k < 1 || lens[0] == 0) return 0;
    cursor = (int *)calloc((size_t)k, sizeof(int));
    if (!cursor) return -1;
    for (i = 0; i < lens[0]; ++i) {
        int32_t p = lists[0][i];
        int ok = 1;
        for (j = 1; j < k; ++j) {
            int32_t target = p + j;
            int idx;
            if (lens[j] >= 8 * lens[0]) {
                idx = gallop(lists[j], lens[j], cursor[j], target);
            } else {
                int c = cursor[j];
                while (c < lens[j] && lists[j][c] < target) ++c;
                idx = c;
            }
            if (idx >= lens[j] || lists[j][idx] != target) { ok = 0; break; }
            cursor[j] = idx;
        }
        n += ok;
    }
    free(cursor);
    return n;
}
