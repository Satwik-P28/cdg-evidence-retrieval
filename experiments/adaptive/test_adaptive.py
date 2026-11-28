import unittest
import numpy as np
from cdg_adaptive_test import planner,POOL,ANCHORS,order_for,cohorts

class TestPlanner(unittest.TestCase):
    def test_no_labels_and_budget(self):
        sizes={c:4096*(4+c[1]//10) for c in POOL}
        p=np.zeros((5,len(POOL),2))
        for i,c in enumerate(POOL):p[:,i,0]=c[1]/100;p[:,i,1]=sizes[c]/(4096*12)
        for policy in ("random_retention","random_prior","transfer","boundary"):
            calls=[]
            def get(c):calls.append(c);return sizes[c]
            chosen,trace=planner(POOL,ANCHORS,p,4096*12,205,get,policy)
            self.assertEqual(len(calls),8);self.assertEqual(len(set(calls)),8)
            self.assertEqual(calls[:4],ANCHORS)
            self.assertLessEqual(sizes[chosen],4096*12)
            self.assertEqual(len(trace),8)
    def test_section(self):
        docs=[dict(doc_id=f"p{i//6}|{i//2%3}|{i}") for i in range(12)]
        o=order_for(docs,"section")
        self.assertEqual(sorted(o),list(range(12)))
        self.assertEqual(len({docs[i]["doc_id"].rsplit("|",2)[0] for i in o[:2]}),2)
        self.assertEqual(len({docs[i]["doc_id"].rsplit("|",1)[0] for i in o[:6]}),6)
    def test_disjoint_cohorts(self):
        c=cohorts({str(i):i for i in range(20)},"x",3,4)
        self.assertEqual(len(set().union(*(set(x) for x in c))),12)
