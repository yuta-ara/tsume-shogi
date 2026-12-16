"""Run from repository root. Real observer records plus controlled perturbations."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from common import ROOT,HERE,canon,flip,mirror,unpack,dump
import measures as m
from trace import events,pattern
from rating import axes,rate,features
from rank import rank,human,rho,calibrated

C=json.loads((HERE/'settings.json').read_bytes())
R=unpack(next((ROOT/'light').glob('interest-v4-ply03-*.gz')))[0]
E=events(R,None,C)[0]


def line(word):
    es=[]
    for i,t in enumerate(word):
        e=deepcopy(E)
        e.update(i=i,type='+P',focus=1,who=1,was='+P',dst=22,where=22,king=13,
                 kingdir=(0,1),modes=['contact'],capture=False,taken=False,drop=False,
                 interpose=False,promote=False,promo='none',variants=[],defense='king',
                 fixed={(55,54)},support=[(55,'L',54)],guards=[],checkers=[(1,'+P',22)],
                 opened=set(),blocked=set(),before=(),after=(),delayed=[],reuse=None,
                 ambiguous=False,inventory=(),shape=(),nchecks=1,natural=0,natural_count=0,
                 lure_failure='none',strong=1,longest=1,defense_status='exact',depth=None,
                 probe='none',replies=1,pattern=(t,)*13)
        es.append(e)
    return es


def calc(es):
    metrics,tags=m.analyze(es,C)
    a=axes(es,metrics,tags,C)[1]
    return metrics,tags,a


class Evidence(unittest.TestCase):
    def test_M01_M05_M06_M07_M09(self):
        es=line('A'*51)
        v,t,a=calc(es)
        self.assertEqual(v['M01']['max'],51)
        self.assertEqual(v['M01']['share'],1)
        self.assertEqual(v['M01']['average'],51)
        self.assertEqual(v['M05']['max'],50)
        self.assertEqual(v['M06']['max'],51)
        self.assertEqual(v['M06']['turns'],0)
        self.assertEqual(v['M07']['max'],51)
        self.assertEqual(v['M09']['max'],51)
        self.assertGreater(a['M'],.95)
        self.assertEqual(a['E'],1)
        self.assertLess(calibrated(50-45*a['M']-15,70,10,C['calibration']),10)
        es[1].update(fixed={(55,45)},kingdir=(1,0),focus=2,nchecks=2)
        self.assertFalse(m.chain(es[0],es[1]))
        self.assertEqual(calc(es)[0]['M06']['turns'],2)
    def test_M02_M03_M04(self):
        for word,n in [('AAAAAA',1),('ABABAB',2),('ABCABC',3),('ABCDEF',6),
                       ('ABCDABCD',4),('ABCDEFGHIJ'*2,10),('XYABCABCZ',6)]:
            self.assertEqual(m.compress(word)[0],n)
        es=line('ABCABC')
        es[3]['pattern']=('A',)*12+('Z',)
        v=calc(es)[0]
        self.assertEqual(v['M02']['exact'],0)
        self.assertEqual(v['M03'][0][:3],[0,6,3])
        self.assertEqual(v['M04']['ratio'],.5)
        self.assertEqual(v['M04']['repeat'],.5)
    def test_M08_T01_T02_T03(self):
        es=line('ABC')
        es[0].update(taken=True,was='+R')
        es[1].update(taken=True)
        v,t,a=calc(es)
        self.assertEqual(v['M08'],[0,1])
        self.assertEqual(t['T01'],[0,1])
        self.assertEqual(t['T02'],[1])
        self.assertEqual(t['T03'],[0])
        es[1].update(dst=23,promo='noncheck')
        v,t,b=calc(es)
        self.assertFalse(v['M08'])
        self.assertGreater(b['T'],a['T'])
    def test_T04_T05_T12_T14(self):
        es=line('AB')
        es[0]['interpose']=True
        es[1].update(drop=True,reuse=(0,13,True))
        t=calc(es)[1]
        self.assertEqual(t['T04'],[0])
        for key in ('T05','T12','T14'):self.assertEqual(t[key],[1])
        es[1]['reuse']=(0,13,False)
        self.assertFalse(m.T05(es,1))
    def test_T06_T07_T08(self):
        es=line('ABC')
        es[0].update(drop=True,variants=['P*7c'])
        es[1].update(variants=['3c2b'],promo='noncheck')
        _,t,a=calc(es)
        self.assertEqual(t['T06'],[1])
        self.assertEqual(t['T07'],[0])
        self.assertEqual(t['T08'],[1])
        es[1]['promo']='escape'
        self.assertGreater(calc(es)[2]['T'],a['T'])
    def test_T09_T10_T11_T13_T15_T16(self):
        es=line('AB')
        es[1].update(modes=['double','discovered'],king=14,focus=2,blocked={13},
                     direction=(-1,1),natural=.9,lure_failure='escape')
        t=calc(es)[1]
        for key in ('T09','T10','T13','T15','T16'):self.assertEqual(t[key],[1])
        self.assertEqual(t['T11'],[0])
        es[1]['lure_failure']='unknown'
        self.assertFalse(m.T16(es,1))
    def test_D01_to_D06(self):
        es=line('ABABAB')
        for e in es[1::2]:e.update(checkers=[(3,'R',11)],modes=['ray'],focus=3)
        d,t,a=calc(es)
        self.assertEqual(d['D01'],{'+P':3,'R':3})
        self.assertEqual(d['D02'],3)
        self.assertEqual(d['D03']['ray'],3)
        self.assertEqual(d['D04']['bits'],1)
        self.assertAlmostEqual(m.entropy('ABCD')[1],1)
        self.assertEqual(d['D05'][2]['counts'],[3,2])
        self.assertEqual(d['D05'][5]['kinds'],2)
        self.assertEqual(d['D06']['types'],1)
        self.assertAlmostEqual(d['D06']['density'],5/6)
    def test_C01_to_C06(self):
        es=line('ABC')
        es[1].update(nchecks=5,lure='2c2b+',natural=.8,natural_count=2,depth=2,
                     probe='no_check',promo='escape',focus=2,replies=4,longest=2,strong=3)
        v=calc(es)[0]
        self.assertEqual(v['C01'],[1,5,1])
        self.assertEqual(v['C02'],[None,2,None])
        self.assertEqual(v['C03'][1],['2c2b+',.8,2])
        self.assertEqual(v['C04'][1],[4,3,2,'exact'])
        self.assertEqual(v['C05'],[1,2])
        self.assertEqual(v['C06'],[1])
    def test_functional_cycles_X01_X02_X03(self):
        es=line('ABABABZ')
        base=calc(es)[2]['M']
        es[2]['shape']=('change',)
        self.assertEqual(calc(es)[2]['M'],base)
        es[2].update(opened={15},after=((1,0),),fixed=set())
        es[3].update(inventory=(('G',1),),focus=3)
        es[-1].update(delayed=[(6,1)],promo='escape')
        v,t,a=calc(es)
        self.assertEqual(v['X01'],[[1,6,6]])
        self.assertIn(2,v['X02'])
        self.assertEqual(v['X03'],[6])
        self.assertLess(a['M'],base)
    def test_extension(self):
        for word in ['A','AB','ABC']:
            def value(k):return sum(C['axes'][t]*z for t,z in calc(line(word*k))[2].items())
            self.assertLessEqual(value(8),value(2)+1e-6)
    def test_reflection_and_cached_rescore(self):
        q=dict(id=R['id'],sfen=mirror(R['s']),pv=list(map(flip,R['pv'])),
               plies=len(R['pv']),verification={'status':'verified'})
        r=canon(q,False)
        self.assertEqual((r['s'],r['pv']),(R['s'],R['pv']))
        r['obs']=R['obs']
        first=features(R,None,C)
        other=features(r,None,C)
        blob=dump(first)
        with patch('rating.events',side_effect=AssertionError):
            a=rate(first,C,'v')
            self.assertEqual(a,rate(json.loads(blob),C,'v'))
            self.assertEqual(a,rate(other,C,'v'))
            c=deepcopy(C)
            c['axes']['T']=0
            self.assertNotEqual(rate(first,c,'v')['raw'],a['raw'])
            self.assertEqual(dump(first),blob)
    def test_unknown(self):
        deep=[[['fake',[],'budget'],None,[]] for o in R['obs']]
        for v,e in zip(deep,events(R,None,C)):v[0][0]=e['lure']
        f=features(R,deep,C)
        self.assertTrue(all(t[9]=='budget' for t in f['track']))
        self.assertTrue(all(d is None for d in f['features']['C02']))
        self.assertTrue(rate(f,C,'v')['search']['budget'])
    def test_rank_and_labels(self):
        r=[dict(id=k,raw=v,plies=5) for k,v in zip('abc',[100,90,30])]
        rank(r,C)
        self.assertEqual(human(r,dict(a=1,b=2,c=3))['spearman'],-1)
        self.assertEqual(human(r,dict(a=3,b=2,c=1))['pair_agreement'],1)
        self.assertIsNone(human(r,{})['spearman'])
        self.assertEqual(rho([1,2,2],[1,2,2]),1)


if __name__=='__main__':unittest.main()
