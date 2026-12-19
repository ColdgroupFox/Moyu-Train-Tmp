from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os
import replay_p81 as p


class Holdout(TestCase):
    def test_embedded_replay(self):
        import hashlib,json,zipfile
        if not os.getenv('P75_REPLAYS'):
            self.skipTest('需要本地原录像')
        paths=list(Path(os.environ['P75_REPLAYS']).rglob('*.jsonl'))
        digest=lambda b:hashlib.sha256(b).hexdigest().upper()
        with TemporaryDirectory() as d:
            z=Path(d)/'mixed.zip'
            records=[]
            with zipfile.ZipFile(z,'w') as out:
                for i,(key,data) in enumerate(self.old.items()):
                    f=next(q for q in paths if q.with_suffix('.evidence.json').exists()
                           and digest(q.with_suffix('.evidence.json').read_bytes())==key)
                    out.writestr(key+'.evidence.json',f.with_suffix('.evidence.json').read_bytes())
                    r=dict(sha256=key,rounds=data['resultCount'],timeline=True)
                    if i:
                        out.writestr(key+'.jsonl',f.read_bytes())
                        r['replaySha256']=digest(f.read_bytes())
                    records.append(r)
                out.writestr('manifest.json',json.dumps(dict(schema='moyu.research.export.v2',records=records)))
            original=p.raw.exported_attachments
            def fixture(path,*args):
                return {} if path==p.source.SAMPLE else original(path,*args)
            with patch.object(p.raw,'exported_attachments',side_effect=fixture):
                _,stats=p.analyze(Path(d),z)
            self.assertEqual(stats['筛选'],{'已配对':3,'仅附件':1})
            self.assertEqual(stats['事后重建']['回合'],140)
            with zipfile.ZipFile(z,'w') as out:
                r=records[-1]
                key=r['sha256']
                out.writestr(key+'.evidence.json',f.with_suffix('.evidence.json').read_bytes())
                out.writestr(key+'.jsonl',b'changed')
                out.writestr('manifest.json',json.dumps(dict(schema='moyu.research.export.v2',records=[r])))
            with self.assertRaisesRegex(ValueError,'replay digest'):
                original(z)

    @classmethod
    def setUpClass(cls):
        cls.old=p.raw.exported_attachments(p.source.SAMPLE)
        cls.one=next(iter(cls.old.values()))

    def test_history_without_raw(self):
        with TemporaryDirectory() as d:
            _,s=p.analyze(Path(d),p.source.SAMPLE)
        self.assertEqual(s['筛选'],{'历史样本':4})
        self.assertEqual(s['新局'],0)

    def test_reverse(self):
        other=deepcopy(self.one)
        for e in other['events']:
            for a in e.get('rawActions') or []:
                a['mine']=not a['mine']
        self.assertEqual(p.signature(other),p.signature(self.one))

    def test_mixed_export(self):
        fake=deepcopy(self.one)
        next(e for e in fake['events'] if e['phase']=='result')['rawActions'][0]['skillId']+=100
        bad=deepcopy(fake)
        bad['complete']=False
        with TemporaryDirectory() as d,patch.object(p.raw,'exported_attachments',
                side_effect=[self.old,dict(old=self.one,bad=bad,a=fake,b=fake)]):
            _,s=p.analyze(Path(d),Path('synthetic.zip'))
        self.assertEqual(s['筛选'],{'历史样本':1,'格式或配对异常':1,'仅附件':1,'批内重复候选':1})
        self.assertEqual(s['上限样本'],len(p.health(fake)))
        self.assertEqual(s['基础费用'],{})

    def test_hp_no_post_fit(self):
        other=deepcopy(self.one)
        rows=p.health(other)
        self.assertTrue(rows)
        other['events'][0]['clientOwn']['maxHp']+=1
        scored=p.health(other)
        self.assertEqual(rows[0]['预测'],scored[0]['预测'])
        self.assertFalse(scored[0]['相符'])
        other['events'][0]['panel']['fresh']=False
        self.assertEqual(p.health(other),[])

    def test_ack_no_post_fit(self):
        row=dict(round=1,sides=dict(clientOwn=dict(before=dict(slot=(1,5),pp={'123':6}))))
        events=[dict(kind='request',slot=1,skillId=123,skillType=1),
                dict(kind='ack',requestType=1,code=0,slot=1,skillSlot=1,ppLeft=4),
                dict(kind='settlement')]
        x=p.fees([row],dict(events=events))[0]
        self.assertEqual((x['预测'],x['结论']),(5,'差异'))
        events[1]['code']=1
        self.assertEqual(p.fees([row],dict(events=events))[0]['结论'],'不可评分')

    def test_pipeline_on_calibration_only(self):
        if not os.getenv('P75_REPLAYS'):
            self.skipTest('需要本地原录像')
        # 仅测试分支连通性，无输出文件，不计入留出集。
        with patch.object(p.raw,'exported_attachments',side_effect=[{},self.old]):
            _,s=p.analyze(Path(os.environ['P75_REPLAYS']),p.source.SAMPLE)
        self.assertEqual(s['基础费用'],{'相符':156})
        self.assertEqual(s['事后重建']['回合'],174)
