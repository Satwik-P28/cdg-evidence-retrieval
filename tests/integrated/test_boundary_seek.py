"""Independent tests of both candidate arms and adaptive engine query paths."""
import random
import unittest

from cdg.temporal import Alignment, EqualRegion, SharedIndex


def starts(seq, q):
    return tuple(i for i in range(len(seq)-len(q)+1)
                 if tuple(seq[i:i+len(q)]) == tuple(q))


class BoundarySeekTests(unittest.TestCase):
    def test_random_all_offsets(self):
        rng = random.Random(20261204)
        checks = 0
        for case in range(1200):
            ref = [rng.randrange(1+case%7) for _ in range(rng.randrange(1,120))]
            rev = ref[:]
            for _ in range(rng.randrange(8)):
                i = rng.randrange(len(rev)+1)
                rev[i:i+rng.randrange(5)] = [rng.randrange(7) for _ in range(rng.randrange(5))]
            shared = SharedIndex.build(ref, rev)
            local = shared.local_postings()
            for m in (1,2,3,7,13):
                if len(rev)<m: continue
                i=rng.randrange(len(rev)-m+1)
                q=tuple(rev[i:i+m])
                if case%4==0: q=q[:-1]+(99,)
                expected=starts(rev,q)
                rr=starts(ref,q)
                for k in range(m):
                    ps=starts(ref,(q[k],))
                    brute=tuple(s for s in range(len(rev)-m+1)
                        if rev[s+k]==q[k] and any(
                            z.rev_start<=s+k<z.rev_end and not(z.rev_start<=s and s+m<=z.rev_end)
                            for z in shared.alignment.regions))
                    for method in ("scan","seek","adaptive"):
                        got=tuple(shared._copied_boundary_starts(ps,k,m,method=method))
                        self.assertEqual(got,brute)
                    self.assertEqual(shared.match_starts(q,rr,ref,k,ps,local),expected)
                    self.assertEqual(shared.match_starts(q,rr,ref,k,ps,local,revision_token_ids=tuple(rev)),expected)
                    self.assertEqual(shared.count_anchor(q,rr,ref,k,ps,local),len(expected))
                    self.assertEqual(shared.count_anchor(q,rr,ref,k,ps,local,revision_token_ids=rev),len(expected))
                    checks+=1
        self.assertGreater(checks,15000)
        print("boundary offset oracle cases:",checks)

    def test_adjacent_short_regions(self):
        ref=(7,)*64
        regions=Alignment((EqualRegion(0,3,0),EqualRegion(3,5,3),EqualRegion(5,64,5)))
        shared=SharedIndex(64,regions,(),())
        for m in range(1,24):
            q=(7,)*m
            rr=starts(ref,q)
            for k in range(m):
                ps=starts(ref,(7,))
                brute=tuple(s for s in range(65-m) if not shared.fully_copied(s,m))
                for method in ("scan","seek","adaptive"):
                    self.assertEqual(tuple(shared._copied_boundary_starts(ps,k,m,method=method)),brute)
                self.assertEqual(shared.match_starts(q,rr,ref,k,ps,{}),rr)
                self.assertEqual(shared.count_anchor(q,rr,ref,k,ps,{}),len(rr))


if __name__=="__main__":
    unittest.main()
