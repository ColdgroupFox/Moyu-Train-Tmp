from moyu import extract,default_cache,publish,ROOT
from build import render,read
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import hashlib, csv, shutil
def test():
    snap=read(ROOT/'output/snapshot.json')
    with TemporaryDirectory() as t:
        folder=Path(t)
        out=folder/'output'
        publish(snap,out,render)
        def sha():return hashlib.sha256((out/'ladder.sqlite').read_bytes()).digest()
        original=sha()
        assert original==hashlib.sha256((ROOT/'output/ladder.sqlite').read_bytes()).digest()
        publish(snap,out,render)
        assert not list(folder.glob('output.backup-*'))
        bad=deepcopy(snap)
        bad['skills'].pop()
        try:publish(bad,out,render)
        except (ValueError,AssertionError,KeyError):pass
        else:raise AssertionError('缺失技能未被拦截')
        assert sha()==original
        changed=deepcopy(snap)
        next(x for x in changed['skills'] if x['id']==4002)['ppMax']+=1
        publish(changed,out,render)
        with (out/'changes.csv').open(encoding='utf-8-sig') as f:
            diff=list(csv.DictReader(f))
        assert len(diff)==1 and diff[0]['id']=='4002' and diff[0]['field']=='pp_max'
        assert sha()!=original and hashlib.sha256(next(folder.glob('output.backup-*/ladder.sqlite')).read_bytes()).digest()==original
        live=default_cache()
        if (live/'manifest.json').exists():
            for name in ('manifest.json','spirits.json','spirit_skills.json','talents.json'):
                shutil.copyfile(live/name,folder/name)
            extract(folder)
            (folder/'talents.json').write_bytes(b'{}')
            try:extract(folder)
            except ValueError as e:assert '校验失败' in str(e)
            else:raise AssertionError('损坏的文件未被拦截')
            print('缓存哈希异常测试通过')
        print('离线复现、重复更新、缺项保护、PP 变化与备份测试通过')
if __name__=='__main__':test()
