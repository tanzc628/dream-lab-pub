import unittest
import numpy as np
from .ops import project,sample,visibility

class Tools(unittest.TestCase):
    def setUp(self):
        self.cam=dict(w=11,h=9,fx=12.,fy=10.,cx=5.5,cy=4.5,world_to_camera=np.eye(4).tolist(),background=[1,1,1])
    def test_bilinear(self):
        q,ok=project([[0,0,2],[0,0,-1],[1,1,.1],[1/12,.1,2]],self.cam)
        self.assertEqual(ok.tolist(),[True,False,False,True])
        np.testing.assert_allclose(q[ok],[[5,4],[5.5,4.5]])
        plane=np.arange(99).reshape(9,11)
        np.testing.assert_allclose(sample(plane,q[ok]),[49,55])
        with self.assertRaises(ValueError):sample(plane,q)
    def test_occlusion(self):
        g=np.zeros((2,14),np.float32)
        g[:,2]=[1,2];g[:,3:6]=.1;g[:,6]=1;g[:,13]=.8
        orig=g.copy()
        a=visibility(g,[False,True],self.cam)
        b=visibility(g[1:],[True],self.cam)
        self.assertLess(a[4,5],b[4,5]*.3)
        self.assertEqual(float(a[0,0]),0.)
        self.assertTrue(np.array_equal(g,orig))

if __name__=='__main__':unittest.main()
