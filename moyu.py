"""Read only the three official base tables. No login or network required."""
from pathlib import Path
import os, json, hashlib, tempfile, csv, sqlite3
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent
def default_cache():
    if os.getenv('MOYU_CACHE'): return Path(os.environ['MOYU_CACHE'])
    paths=[Path(os.getenv('APPDATA') or Path.home()/'.config'),Path.home()/'AppData/Roaming']
    return next((p/'Moyu/data/current' for p in paths if (p/'Moyu/data/current/manifest.json').is_file()),paths[0]/'Moyu/data/current')
def extract(d):
    ids=json.loads((ROOT/'input/ids.json').read_bytes())
    raw=(d/'manifest.json').read_bytes()
    manifest=json.loads(raw)
    if manifest['schemaVersion']!=1: raise ValueError('未知清单版本')
    snap={'source':{k:manifest[k] for k in ('sourceVersion','sourceSha256','generatedAt')},'hashes':{}}
    for group,file,keys in [('skills','spirit_skills.json','id name property damageType attackType power ppMax speed'),('pets','spirits.json','id name features stats getForm'),('talents','talents.json','id name')]:
        buf=(d/file).read_bytes()
        sha=hashlib.sha256(buf).hexdigest().upper()
        if sha!=manifest['files'][file].upper():raise ValueError('校验失败 '+file)
        snap['hashes'][file]=sha
        rows=json.loads(buf)
        if group=='talents':rows=[dict(id=int(i),name=t['name']) for i,t in rows.items()]
        expected={v:k for k,v in ids[group].items()}
        found={}
        for row in rows:
            i=row['id']
            if i not in expected:continue
            if row['name'].strip()!=expected[i]:raise ValueError(f'{group} {i} 名称变化 {row["name"]}，请核查')
            item={k:row[k] for k in keys.split()}
            item['name']=expected[i]
            if i in found and item!=found[i]: raise ValueError(f'{group} {i} 重复冲突')
            if group=='skills' and (type(item['ppMax'])!=int or item['ppMax']<=0 or type(item['speed'])!=int or item['damageType'] not in (1,2,3) or not 1<=item['property']<=21 or item['attackType'] is None or not (item['power']=='--' or str(item['power']).isdigit())):raise ValueError(f'技能字段异常 {i}')
            if group=='pets' and (item['getForm'].upper()=='BOSS' or not item['features'] or not all(type(item['stats'][k])==int and item['stats'][k]>0 for k in ('hp','atk','def','ma','md','spd'))):raise ValueError(f'宠物字段异常 {i}')
            found[i]=item
        if expected.keys()!=found.keys():raise ValueError(f'{group} 缺少 {expected.keys()-found.keys()}')
        snap[group]=[found[i] for i in sorted(found)]
    if raw!=(d/'manifest.json').read_bytes():raise ValueError('读取期间缓存发生变化，请重试')
    return snap

def publish(snap,out,render):
    from check import verify
    out=out.resolve()
    if out.exists() and any(out.iterdir()) and not (out/'ladder.sqlite').is_file():
        raise ValueError('输出目录须为空或已有本项目数据库')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/'output'
        render(snap,stage)
        (stage/'snapshot.json').write_bytes(json.dumps(snap,ensure_ascii=False,indent=1).encode())
        verify(stage)
        changes=[]
        if (out/'ladder.sqlite').exists():
            for table,key,columns in [('skills','skill_id','skill pp_max power priority property_id damage_type attack_type'),('pets','pet_id','pet hp atk def ma md spd types'),('talents','talent_id','bloodline')]:
                def load(folder):
                    db=sqlite3.connect((folder/'ladder.sqlite').as_uri()+'?mode=ro',uri=True)
                    try:return {i:v for i,*v in db.execute(f"SELECT {key},{','.join(columns.split())} FROM {table}")}
                    finally:db.close()
                before,after=load(out),load(stage)
                if before.keys()!=after.keys():raise ValueError('编号范围变化 '+table)
                for i in sorted(after):
                    for field,a,b in zip(columns.split(),before[i],after[i]):
                        if a!=b:changes.append([table,i,after[i][0],field,a,b])
        with (stage/'changes.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['table','id','name','field','old','new']);w.writerows(changes)
        if out.exists() and all((out/p.name).is_file() and (out/p.name).read_bytes()==p.read_bytes() for p in stage.iterdir() if p.name!='changes.csv'):
            print('数据无变化');return
        backup=out.with_name(out.name+'.backup-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
        if out.exists():out.rename(backup)
        try:stage.rename(out)
        except Exception:
            if backup.exists():backup.rename(out)
            raise
        print('基础字段变化',len(changes),'输出',out)

