#include <stdint.h>
#include <stddef.h>
#define M 4096u
#define L (1u<<23)
/* Tables are validated by caller once at model load. Returns 0 on exact
 * terminal state and full input consumption, negative on malformed input. */
int hecg_decode(const uint8_t *src, size_t len, uint8_t *out, size_t n,
                const uint16_t *freq, const uint16_t *cum,
                const uint8_t *lookup, unsigned rows) {
    if (!src || !out || !freq || !cum || len<4 || n>512 || (rows!=1 && rows!=257)) return -1;
    uint32_t state=((uint32_t)src[0]<<24)|((uint32_t)src[1]<<16)|((uint32_t)src[2]<<8)|src[3];
    if (state<L || state>=L*256u) return -2;
    size_t i=4; unsigned prev=256;
    for (size_t j=0;j<n;j++) {
        unsigned k=rows==1?0:prev, slot=state&(M-1), b;
        const uint16_t *c=cum+k*257u, *f=freq+k*256u;
        if (lookup) b=lookup[k*M+slot];
        else {
            unsigned lo=0,hi=256;
            while (hi-lo>1) { unsigned mid=(hi+lo)/2; if (c[mid]<=slot)lo=mid;else hi=mid; }
            b=lo;
        }
        if (!f[b] || slot<c[b] || slot>=c[b+1]) return -3;
        uint64_t next=(uint64_t)f[b]*(state>>12)+slot-c[b];
        if (next>=L*256ull) return -4;
        state=(uint32_t)next;
        while (state<L) { if(i>=len)return -5;state=(state<<8)|src[i++]; }
        out[j]=(uint8_t)b;prev=b;
    }
    return i==len && state==L?0:-6;
}
