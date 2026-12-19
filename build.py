"""Reproduce the 2026-12-12 forum inventory. Python 3.10+, standard library."""
from pathlib import Path
import argparse, json, csv, sqlite3, hashlib, collections
TYPES='普通 火 水 电 草 冰 武 毒 土 翼 萌 虫 石 幽灵 龙 恶魔 机械 光 神火 神草 神水'.split()
DAMAGE={1:'物理',2:'魔法',3:'变化'}
# Hand-checked against the corresponding timed effects in the same pet section.
ALIASES={('革凡普王','怀霜凌云'):(2227,'怀霜临云'),('革凡普王','宵练飞雪'):(2231,'霄练飞雪')}
ROOT=Path(__file__).resolve().parent
def read(p): return json.loads(p.read_bytes())
def norm(x): return str(x).strip()
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest().upper()
def index(rows):
    out=collections.defaultdict(list)
    for r in rows: out[norm(r['name'])].append(r)
    return out
def render(snap,out):
    rows=read(ROOT/'input/forum.json')
    assert len(rows)==len(set(t[2] for t in rows))==166
    assert len(set(t[-1] for t in rows))==155
    pets=index(snap['pets'])
    skills=index(snap['skills'])
    talents=index(snap['talents'])
    out.mkdir(parents=True,exist_ok=True)
    data={k:[] for k in ('pets','skills','talents','review','differences')}
    def note(name,item,reason,detail=''):
        data['review'].append(dict(pet=name,item=item,issue=reason,detail=detail))
    for cost,label,name,pid,page,floor,edited,blood,learn,line in rows:
        # Keep all names in the scope. The ID range is only a candidate filter.
        pp=[p for p in pets[name] if p['id']<10000 and p['getForm'].upper()!='BOSS']
        pet=pp[0] if len(pp)==1 else {}
        if not pet: note(name,'','宠物ID待核')
        if not learn: note(name,'','未定位独立技能段','不继承同组其他宠物的技能')
        if name in ('伊里斯','伊莉斯'): note(name,'','两名连排，共享解析','按共同候选记录，配招归属需确认')
        url='https://17roco.gamebbs.qq.com/forum.php?mod=redirect&goto=findpost&ptid=152843&pid='+pid if pid else ''
        source=f'https://17roco.gamebbs.qq.com/forum.php?mod=viewthread&tid=152843&page={page}' if page else ''
        ps=pet.get('stats',{})
        data['pets'].append(dict(entry=line,magic=cost,group_name=label,pet=name,pet_id=pet.get('id'),**{k:ps.get(k) for k in ('hp','atk','def','ma','md','spd')},types=','.join(map(str,pet.get('features',[]))),nav_link=url,source_page=source,floor_seen=floor or None,edited=edited,skill_count=len(learn),source_mode='未匹配' if not learn else '总帖补查' if not pid else '导航及总帖按名定位'))
        for bn in dict.fromkeys(blood):
            ids=talents[bn]
            data['talents'].append(dict(pet=name,bloodline=bn,talent_id=ids[0]['id'] if len(ids)==1 else None))
            if len(ids)!=1:note(name,bn,'血脉ID待核')
        for n,kind,power,mp,priority,extra,loc,hit,tags,err in learn:
            alias=ALIASES.get((name,n))
            candidates=skills[n]
            if alias and not candidates:
                candidates=[x for x in skills[alias[1]] if x['id']==alias[0]]
            def values(x):return (norm(x['power']),x['ppMax'],x['speed'])
            if len(candidates)>1:
                candidates=[x for x in candidates if values(x)==(power or '--',mp,priority)]
            s=candidates[0] if len(candidates)==1 else {}
            origin='Moyu'
            status=[]
            actual_kind=None
            def diff(field,a,b):
                data['differences'].append(dict(pet=name,forum_skill=n,skill_id=s['id'],field=field,forum_value=str(a),mimi_value=str(b),adopted=origin))
                status.append(field)
            if not s:
                status.append('未匹配')
                note(name,n,'技能ID待核',{'怀霜凌云':'候选 2227 怀霜临云','宵练飞雪':'候选 2231 霄练飞雪'}.get(n,''))
            else:
                actual_kind=TYPES[s['property']-1]+'系'+DAMAGE[s['damageType']]
                if s['name'].strip()!=n:diff('名称异写',n,s['name'])
                if actual_kind[:-3]!=kind[:-2].removesuffix('系'):diff('属性',kind[:-2],actual_kind[:-2])
                if actual_kind[-2:]!=kind[-2:]:diff('伤害类别',kind[-2:],actual_kind[-2:])
                for field,a,b in zip(['威力','PP','先手'],(power,mp,priority),values(s)):
                    if a and a!=b:diff(field,a,b)
                if err:diff('原帖多值',err,s['ppMax'])
            m_power=s.get('power')
            data['skills'].append(dict(pet=name,pet_id=pet.get('id'),skill=norm(s['name']) if s else n,skill_id=s.get('id'),
                pp_max=s.get('ppMax'),power=int(m_power) if m_power and m_power!='--' else None,
                priority=s.get('speed'),kind=actual_kind,property_id=s.get('property'),damage_type=s.get('damageType'),attack_type=s.get('attackType'),
                base_source=origin if s else '未匹配',effect_source='论坛',forum_skill=n,forum_kind=kind,
                section='补充' if extra else '正文',forum_power=power,forum_pp=None if err else mp,forum_priority=priority,mimi_power=s.get('power'),mimi_pp=s.get('ppMax'),mimi_priority=s.get('speed'),hit_hints='|'.join(dict.fromkeys(hit)),keywords='|'.join(tags),check_result=('待匹配' if not s else '采用'+origin if status else '已核对'),page=page,floor_seen=floor,line_seen=loc))
    ss=data['skills']
    assert len(set((r['pet'],r['skill']) for r in ss))==len(ss)
    assert {r['skill'] for r in ss if r['pet']=='厄影潘多拉'}==set('魔能初现 湮沦暗涌 缚影漩涡 欢愉藏锋 魇梦哀歌 内讧 玉殒'.split())
    assert not any(r['pet']=='御械女帝' and r['skill']=='源古水环' for r in ss)
    assert all(r['skill_id']==1753 for r in ss if r['skill']=='幻光千影')
    canonical={(r['pet'],r['forum_skill']):r['skill'] for r in ss}
    tt=read(ROOT/'input/terms.json')
    data['evidence']=[]
    for pet_name,groups in tt['pets'].items():
        owner=next(r for r in data['pets'] if r['pet']==pet_name)
        for title,terms in groups.items():
            kind,item=title.split('/',1)
            if kind=='技能':item=canonical[(pet_name,item)]
            for line,*tokens in terms:
                data['evidence'].append(dict(pet=pet_name,category=kind,item=item,floor_seen=owner['floor_seen'],line_seen=line,search_terms=' '.join(tt['vocabulary'][i] for i in tokens)))
    for row in ss:
        if not row['skill_id']:
            assert all(row[k] is None for k in ('pp_max','priority','power','kind','property_id','damage_type','attack_type'))
            continue
        ref=next(x for x in skills[row['skill']] if x['id']==row['skill_id'])
        assert [row[k] for k in ('pp_max','priority','property_id','damage_type','attack_type')]==[ref[k] for k in ('ppMax','speed','property','damageType','attackType')]
        assert row['power']==(None if ref['power']=='--' else int(ref['power']))
    print(collections.Counter(r['field'] for r in data['differences']))
    db=sqlite3.connect(':memory:')
    with db:
        for table,items in data.items():
            keys=list(items[0])
            with (out/(table+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(items)
            db.execute('DROP TABLE IF EXISTS '+table)
            typ=lambda k:'INTEGER' if all(r[k] is None or type(r[k])==int for r in items) else 'TEXT'
            db.execute('CREATE TABLE '+table+'('+','.join('"'+k+'" '+typ(k) for k in keys)+')')
            db.executemany('INSERT INTO '+table+' VALUES ('+','.join('?' for k in keys)+')',[list(r.values()) for r in items])
        db.execute('CREATE VIEW skill_base AS SELECT DISTINCT skill_id,skill,property_id,damage_type,attack_type,kind,power,pp_max,priority,base_source FROM skills WHERE skill_id IS NOT NULL')
        db.execute('CREATE UNIQUE INDEX pet_key ON pets(pet)')
        db.execute('CREATE UNIQUE INDEX relation_key ON skills(pet,skill)')
        db.execute('CREATE INDEX skill_lookup ON skills(skill_id)')
        db.execute('CREATE INDEX evidence_lookup ON evidence(pet,item)')
    db.execute("CREATE VIEW unambiguous_skills AS SELECT s.* FROM skills s WHERE NOT EXISTS (SELECT 1 FROM review r WHERE r.pet=s.pet)")
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    print(db.execute('SELECT magic,count(distinct entry),count(*),sum(skill_count>0),sum(skill_count) FROM pets GROUP BY magic ORDER BY magic DESC').fetchall())
    print('skills',db.execute('SELECT count(*),count(distinct skill),count(skill_id),count(distinct skill_id),sum(section="补充") FROM skills').fetchone())
    print('pets',db.execute('SELECT count(pet_id),sum(skill_count>0),sum(source_mode="总帖补查") FROM pets').fetchone())
    print('bloodlines',len(data['talents']),collections.Counter(r['issue'] for r in data['review']))
    import tempfile
    with tempfile.NamedTemporaryFile(dir=out,suffix='.sqlite',delete=False) as stage:
        stage_path=Path(stage.name)
    dst=sqlite3.connect(stage_path)
    db.backup(dst)
    dst.close()
    db.close()
    stage_path.replace(out/'ladder.sqlite')
if __name__=='__main__':
    a=argparse.ArgumentParser()
    from moyu import default_cache,extract,publish
    mode=a.add_mutually_exclusive_group()
    mode.add_argument('--moyu',type=Path,default=default_cache())
    mode.add_argument('--snapshot',type=Path)
    a.add_argument('--out',type=Path,default=ROOT/'output')
    opts=a.parse_args()
    if not __debug__:raise RuntimeError('请不要使用 -O')
    snap=read(opts.snapshot) if opts.snapshot else extract(opts.moyu)
    publish(snap,opts.out,render)
