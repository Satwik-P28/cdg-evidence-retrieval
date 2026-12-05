"""Independent graph-world oracle and controlled lineage uncertainty stress."""
import itertools
import random
import unittest
from cdg.hecg.lineage_uncertainty import assess, lineage_worlds
from cdg.hecg.epistemic import probability, fragility


def independent_worlds(votes,must,optional):
    ids=sorted(votes)
    result={}
    for bits in itertools.product((False,True),repeat=len(optional)):
        edges=list(must)+[edge for edge,bit in zip(optional,bits) if bit]
        adj={v:{v} for v in ids}
        for a,b in edges:
            adj[a].add(b);adj[b].add(a)
        # Reachability closure, deliberately not union-find.
        for _ in ids:
            adj={v:set().union(*(adj[w] for w in adj[v])) for v in ids}
        partition=tuple(sorted({tuple(sorted(s)) for s in adj.values()}))
        roots={}
        for component in partition:
            signs={votes[v] for v in component}
            if len(signs)==1:
                roots[component[0]]=next(iter(signs))
        result[partition]=roots
    return result


class LineageWorldContracts(unittest.TestCase):
    def test_exhaustive_small_graphs(self):
        n=4
        ids=list("abcd")
        edges=list(itertools.combinations(ids,2))
        cases=0
        for signs in itertools.product((-1,1),repeat=n):
            votes=dict(zip(ids,signs))
            # All 3^6 classifications: absent, must, optional.
            for states in itertools.product((0,1,2),repeat=len(edges)):
                must=[e for e,s in zip(edges,states) if s==1]
                optional=[e for e,s in zip(edges,states) if s==2]
                expected=independent_worlds(votes,must,optional)
                got=dict(lineage_worlds(votes,must,optional))
                self.assertEqual(got,expected)
                result=assess(votes,must,optional)
                margins=[sum(v.values()) for v in expected.values()]
                fs=[fragility(v)["minimum_removals"] for v in expected.values()]
                self.assertEqual((result["lower_margin"],result["upper_margin"]),(min(margins),max(margins)))
                self.assertEqual((result["min_fragility"],result["max_fragility"]),(min(fs),max(fs)))
                for extremum in result["extrema"].values():
                    self.assertEqual(expected[extremum["partition"]],extremum["root_votes"])
                cases+=1
        print("QEPIC_EXHAUSTIVE_GRAPH_CASES",cases,flush=True)

    def test_random_bounds_and_metamorphic_invariance(self):
        rng=random.Random(952705)
        for _ in range(1200):
            ids=[str(i) for i in range(rng.randrange(1,9))]
            votes={i:rng.choice((-1,1)) for i in ids}
            edges=list(itertools.combinations(ids,2))
            rng.shuffle(edges)
            must=edges[:3]
            optional=edges[3:11]
            before=assess(votes,must,optional)
            extra=assess(votes,must,optional,bad_roots=1,missing_roots=1)
            self.assertLessEqual(extra["lower_margin"],before["lower_margin"])
            self.assertGreaterEqual(extra["upper_margin"],before["upper_margin"])
            flipped=assess({k:-v for k,v in votes.items()},must,optional)
            self.assertEqual(flipped["lower_margin"],-before["upper_margin"])
            self.assertEqual(flipped["upper_margin"],-before["lower_margin"])
            self.assertEqual(before,assess(dict(reversed(list(votes.items()))),
                [(b,a) for a,b in reversed(must)],
                [(b,a) for a,b in reversed(optional)]))
            # Enlarging world space cannot shrink conditional interval.
            smaller=assess(votes,must,optional[:-1])
            self.assertLessEqual(before["lower_margin"],smaller["lower_margin"])
            self.assertGreaterEqual(before["upper_margin"],smaller["upper_margin"])
        print("QEPIC_RANDOM_GRAPH_CASES",1200,flush=True)

    def test_fails_closed_and_cyclic_edges(self):
        with self.assertRaises(ValueError):
            assess({"a":1},optional=[("a","b")])
        with self.assertRaises(ValueError):
            assess({str(i):1 for i in range(7)},optional=list(itertools.combinations(map(str,range(7)),2)))
        votes={"a":1,"b":1,"c":-1}
        result=assess(votes,optional=[("a","b"),("b","c"),("a","c")])
        self.assertEqual(result["worlds"],5)
        self.assertEqual(assess({},optional=[])["decision"],"abstain")

    def test_known_lineage_world_is_contained(self):
        rng=random.Random(721205)
        count=0
        for _ in range(1000):
            roots={str(i):rng.choice((-1,1)) for i in range(4)}
            votes=dict(roots)
            lineage=[]
            for j in range(4):
                parent=rng.choice(list(roots))
                clone="c"+str(j)
                votes[clone]=roots[parent]
                lineage.append((parent,clone))
            false_edges=[e for e in itertools.combinations(sorted(votes),2) if e not in lineage]
            rng.shuffle(false_edges)
            optional=lineage+false_edges[:3]
            bounds=assess(votes,optional=optional)
            p=probability(roots)
            self.assertLessEqual(bounds["lower"],p)
            self.assertGreaterEqual(bounds["upper"],p)
            f=fragility(roots)["minimum_removals"]
            self.assertLessEqual(bounds["min_fragility"],f)
            self.assertGreaterEqual(bounds["max_fragility"],f)
            count+=1
        print("QEPIC_CONTAINMENT_CASES",count,flush=True)


if __name__=="__main__":
    unittest.main()
