"""P13 固定原始队格与配招。资料槽参与队伍计算，禁止当成已实现的招式执行。"""
from dataclasses import replace
from functools import lru_cache
import json
from pathlib import Path

import ladder
from game import Game
from replay_lineup import Replay, build, gear, stat
from replay_state import RecordingGame, Tracker, SIDES, KEYS, alias, p9

# 本地 Moyu/data/current 的 spirits.json、spirit_skills.json，限历史样本缺项。
META=json.loads(Path(__file__).with_name('replay_p13_metadata.json').read_text('utf8'))


@lru_cache(None)
def common_move(sid):
    # 仅用于录像明确给出的配招。复用已核对的技能模板，不扩展工作台合法配招。
    template={614:'塞勒姆',1581:'塞勒姆',90021:'柴可司机',1725:'冬瓜吨吨'}.get(sid)
    if template is None:
        return None
    reg=ladder.pets.get_skill(sid)
    if not reg or reg.handler.__module__!='pets.common_skills':
        return None
    move=ladder.load(template,skills=(sid,)).skills[0]
    return move if move.name==reg.name else None


@lru_cache(None)
def _hit_hints():
    # 资料槽也继承同编号的明确标记，不能因精简元数据漏列而覆盖。
    import sqlite3
    from contextlib import closing
    from pets.common_skills import SUPPLEMENTAL_META
    hints={sid:row.get('hit_hints','') for sid,row in SUPPLEMENTAL_META.items()}
    with closing(sqlite3.connect(ladder.DB.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        hints.update(db.execute("SELECT skill_id,hit_hints FROM skills WHERE hit_hints<>''"))
    return hints


def metadata_skill(item):
    sid=item['id']
    common=common_move(alias(sid))
    if common:
        return common
    row=META['moves'].get(str(sid))
    if not row:
        raise ValueError(f'缺技能资料/{sid}')
    return ladder.Technique(row['name'],row['ppMax'],row['speed'],
        int(row['power']) if str(row['power']).isdigit() else 0,row['damageType']==2,sure=ladder.skill_sure(alias(sid),row.get('hit_hints') or _hit_hints().get(alias(sid))),
        sid=alias(sid),element=ladder.TYPES[row['property']],attack_type=row['attackType'],
        category={1:'物理',2:'魔法'}.get(row['damageType'],'变化'))


def member(p,guardian,catalog,own):
    pid=p['id']
    if pid in catalog:
        common_only=bool(p['skills']) and all(common_move(alias(x['id'])) for x in p['skills'])
        f=build(p,guardian,catalog,own,allow_common_only=common_only)
        mapped={s.sid:s for s in f.skills}
        return replace(f,intimacy=p.get('closeness',0),
                       skills=tuple(mapped.get(alias(x['id'])) or metadata_skill(x) for x in p['skills']))
    row=META['species'].get(str(pid))
    if row is None:
        raise ValueError(f'缺队员资料/{pid}')
    stats=row['stats']
    eq=gear(p)
    def estimate(key,code,gk):
        return stat(stats[key],31,0,100)+eq[code]+guardian[gk]
    return ladder.Fighter(row['name'],p['maxHp'],stat(stats['spd'],31,0,100),
        tuple(metadata_skill(x) for x in p['skills']),estimate('atk',1,'attack'),
        estimate('def',2,'defense'),estimate('ma',3,'magic'),estimate('md',4,'magicDefense'),
        types=tuple(ladder.TYPES[k] for k in row['features']),pid=pid,awake=False,
        hit=eq[7],dodge=eq[8],gear_crit=eq[9],gear_anti_crit=eq[10],source='录像资料槽')


def executable(f,sid=None):
    plugin=p9.pet_reg.get_plugin(f.name)
    return f.source!='录像资料槽' and plugin is not None and (
        sid is None or sid in plugin.allowed_skills() or
        (common_move(sid) is not None and any(s.sid==sid for s in f.skills)))


def can_attempt(f,sid):
    # 破魔圣光箭允许普通攻击和低血斩杀，改向仍待核。
    return executable(f,sid) or (sid==1525 and f.name=='光之雪莉')


class RosterGame(RecordingGame):
    """限定于离线诊断，不注册新插件、不扩大工作台的可选阵容。"""
    def __init__(self,rows,roster,initial,seed):
        self.heals=[]
        self.modifiers_log=[]
        self.casts=[]
        self.disabled=None
        Game.__init__(self,rows,seed=seed)
        for i,t in enumerate(self.battle.teams):
            t.active=initial[i]-1
            for k,p in enumerate(t.members):
                rec=roster[i][k+1]
                p.hp=rec['hp']
                self.pp[i][k]=[x['pp'] for x in rec['skills']]
        self.auto_replace=False
        memory=[]
        for team in roster:
            row=[]
            for k in sorted(team):
                pet=team[k]
                mem={'local':{}}
                if pet.get('sex') in (1,2):
                    mem['gender']={1:'雄',2:'雌'}[pet['sex']]
                if 'closeness' in pet:
                    mem['intimacy']=pet['closeness']
                row.append(mem)
            memory.append(row)
        self._initialize_lineup(memory)

    def team_modifier(self,kind,owner,slot,target,value):
        self.modifiers_log.append((kind,owner,slot,target,value,self.battle.teams[owner].active))
        if self.disabled==(owner,slot):
            return (0,0,False) if kind=='治疗' else 100
        return value

    def resolve(self,b,i,s,follow,redirect=False):
        if not can_attempt(self.info(i)[0],s.sid):
            raise ValueError(f'技能未映射/{s.sid}')
        if s.sid==1525 and redirect:
            raise ValueError('破魔圣光箭改向待核')
        self.casts.append((i,b.teams[i].active,s.sid,follow))
        return super().resolve(b,i,s,follow,redirect)

    def _advance(self,commands):
        self.modifiers_log.clear()
        self.casts.clear()
        for i,c in enumerate(commands):
            f=self.info(i)[0]
            if not executable(f):
                raise ValueError(f'缺前排插件/{f.pid}')
            if c.startswith('s') and not executable(self.spec[i][int(c[1:])]):
                raise ValueError('换入资料槽')
        return super()._advance(commands)


class FullReplay(Replay):
    game_type=RosterGame
    def __init__(self,opening,catalog,seed=42):
        # 双轨判速、宠物构造共用同一只读资料视图，不改 SQLite。
        catalog = dict(catalog)
        for pid, sp in META['species'].items():
            if int(pid) not in catalog and p9.pet_reg.get_plugin(sp['name']):
                catalog[int(pid)] = dict(sp['stats'], pet_id=int(pid), pet=sp['name'])
        Tracker.__init__(self,catalog)
        self.roster=[]
        self.initial=[]
        self.omitted=[]
        rows=[]
        for i,side in enumerate(SIDES):
            t=opening['teams'][side]
            group={p['slot']:p for p in t['pets']}
            if sorted(group)!=list(range(1,len(t['pets'])+1)) or t['active'] not in group:
                raise ValueError('开场队格异常')
            self.slots[i]=sorted(group)
            self.initial.append(t['active'])
            self.roster.append(group)
            rows.append([member(group[s],t['guardian'],catalog,i==0) for s in self.slots[i]])
        self.g=self.game_type(rows,self.roster,self.initial,seed)

    def correct(self,n,view):
        # 首轮 ready 可能仍是登场被动前的全零强化。保留开场引擎已结算的等级，
        # 后续回合和非零可见快照仍按录像校正，不重复触发登场事件。
        if n == 1 and self.g.turn == 0:
            view = dict(view)
            for i,key in enumerate(KEYS):
                v = view[key]
                team = self.g.battle.teams[i]
                if (v['index'] == team.active+1 and len(v['stages']) == 8
                        and not any(v['stages'])):
                    u = team.front
                    view[key] = dict(v,stages=[u.stages.get(k,0) for k in p9._STAGE_NAMES]+[u.critical])
        for i,key in enumerate(KEYS):
            v=view[key]
            if not executable(self.g.spec[i][self.index(i,v['index'])]):
                raise ValueError(f"缺前排插件/{v['id']}")
        super().correct(n,view)

    def commands_for(self,plan,strict):
        for i,a in enumerate(plan.actions):
            if a and a.kind==1 and not can_attempt(self.g.info(i)[0],alias(a.value)):
                raise ValueError(f'技能未映射/{a.value}')
        return super().commands_for(plan,strict)
