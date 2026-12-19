from contextlib import closing
from collect import parse,collect
from build import ROOT,read
import sqlite3, csv, tempfile, html, hashlib
def verify(out):
    rows=read(ROOT/'input/forum.json')
    names={r[2] for r in rows}
    # Reconstructed markup for testing parser, no saved forum response required.
    for i,row in enumerate(rows):
        blocks=[row[2]]+[f'{n} {k} '+(f'威力{p} ' if p else '')+f'PP{mp} 先手值{s}' for n,k,p,mp,s,*_ in row[8]]
        html_text=f'<td id="postmessage_{i}">'+'<br>'.join(html.escape(x) for x in blocks)+'</td>'
        data=collect(parse(html_text.encode()),names)
        assert [q[:5] for q in data.get(row[2],[])]==[q[:5] for q in row[8]]
    raw='<td id="postmessage_42">赫苏<br>净化 水系魔法 威力80 PP5 先手值9<br>渚雷<br>逆流 恶魔系物理 威力100 PP8 先手值10</td>'
    d=collect(parse(raw.encode('gb18030')),names)
    assert [v[0] for v in d['赫苏']]==['净化'] and d['渚雷'][0][0]=='逆流'
    try:parse(b'<h1>Login</h1>')
    except ValueError:pass
    else:raise AssertionError('unrecognized page')
    with closing(sqlite3.connect((out/'ladder.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
        for t in ['pets','skills','review','talents','evidence','differences']:
            with (out/f'{t}.csv').open(encoding='utf-8-sig',newline='') as f:
                assert list(csv.reader(f))[1:]==[['' if x is None else str(x) for x in r] for r in db.execute('select * from '+t+' order by rowid')]
        assert not db.execute("select pet,item from evidence where category='技能' except select pet,skill from skills").fetchall()
        assert not db.execute("select pet,skill from skills except select pet,item from evidence where category='技能'").fetchall()
        assert db.execute('select count(*) from unambiguous_skills').fetchone()==(822,)
        snap=read(out/'snapshot.json')
        ids=read(ROOT/'input/ids.json')
        for group in ids:
            assert {x['name']:x['id'] for x in snap[group]}==ids[group]
        assert db.execute("select count(*) from skills where base_source='Moyu' and effect_source='论坛'").fetchone()==(838,)
        assert db.execute('select count(*) from skill_base').fetchone()==(749,)
        assert db.execute('select count(talent_id) from talents').fetchone()==(119,)
        assert db.execute('select count(*) from review').fetchone()==(9,)
        assert db.execute('select count(*) from evidence').fetchone()==(4368,)
        assert db.execute("select count(*) from skills where skill_id is null or pet_id is null or pp_max is null or priority is null").fetchone()==(0,)
        assert sorted(db.execute("select skill_id,skill,pp_max,power,priority,property_id,damage_type,attack_type from skill_base"))==sorted((x['id'],x['name'],x['ppMax'],None if x['power']=='--' else int(x['power']),x['speed'],x['property'],x['damageType'],x['attackType']) for x in snap['skills'])
        assert db.execute("select count(*) from skills where pet_id=3448 and skill_id between 4002 and 4005").fetchone()==(4,)
        assert db.execute("select skill_count from pets where pet_id=3447").fetchone()==(0,)
        assert db.execute("select talent_id from talents where bloodline='审判剑气'").fetchone()==(136,)
        assert db.execute("select count(pet_id) from pets").fetchone()==(166,)
        assert not db.execute('select skill_id from skill_base group by skill_id having count(*)>1').fetchall()
        print('OK | 166 scope entries | 838 relations | 6 CSV tables | shared post | invalid input')
if __name__=='__main__':verify(ROOT/'output')

