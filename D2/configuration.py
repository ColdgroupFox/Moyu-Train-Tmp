"""局面参数和规则覆盖。字段白名单只接受数据，不运行配置中的代码。"""
import stage_core
import status_core
from copy import deepcopy
from rules215 import BUFF,OPS,attach
from extensions214 import EXTRA_OPS,TIMED,register,validate_extension
from conditions import EXTRA,HOOKS,TYPES,validate_extra
from dataclasses import replace
from audit import STATS,KNOWN,GROUPS,STAGE_RULES
from mechanics import integer
from lifecycle import Healing,Mark
from field_core import CAST_OPS,cast_name
from rules28 import Board,ground,project,default_rules,CHART,GODS

def flag(value):
    if type(value)!=bool:raise ValueError('开关需为布尔值')
    return value

def initial():
    return dict(hp=-1,shield=-1,critical=0,stages=dict.fromkeys(STATS,0),
                ticks={},deep_sleep=False,pp=[-1]*4,blind=[0]*4,defence={},immunity=[],locks=[])

def techniques(pet,b):
    n=len(pet.skills)
    seq=[k for k in b.get('slots',[0,1,2,3]) if k<n] if n<4 else b.get('slots',[0,1,2,3])
    if sorted(seq)!=list(range(n)):raise ValueError('技能格必须各出现一次')
    values=b.get('accuracy',[100]*4)
    profiles=b.get('profiles',[{} for _ in range(4)])
    if len(values)!=4 or len(profiles)!=4:raise ValueError('技能配置必须有四项')
    moves=[]
    for k in seq:
        s=pet.skills[integer(k,0,n-1)]
        cfg=profiles[k].copy()
        for key,v in list(cfg.items()):
            if key=='category' and v in ('物理','魔法','变化'):pass
            elif key in ('force_crit','fixed_formula','early_force'):flag(v)
            elif key=='fixed_roll':integer(v,80,100)
            elif key=='power':integer(v,0,65535)
            elif key in ('attack_pct','defense_pct'):integer(v,1,1000)
            elif key=='invalid_types' and isinstance(v,list) and set(v)<=TYPES:cfg[key]=tuple(v)
            elif key in ('magic','silent','hide_numbers','blind_over_sure','miss_on_dodge','shield_mercy','pierce','bypass','hidden','inducible','sure','automatic'):flag(v)
            elif key=='combo':integer(v,0,8)
            elif key in ('parts','extra','repeats'):integer(v,int(key=='parts'),255)
            elif key=='hits':integer(v,1,20)
            elif key=='target' and v in ('对方','自身','全场'):pass
            elif key=='independent' and set(v)<={'威力','效果'}:cfg[key]=tuple(v)
            elif key=='effects':
                validate_effects(v)
                if any(x['op']=='限换' for x in v):cfg.setdefault('pierce',True)
            else:raise ValueError('未知技能参数 '+key)
        if cfg.get('automatic',s.automatic) or any(x['op'] in ('诱导','凝视') for x in cfg.get('effects',s.effects)):cfg['inducible']=False
        if cfg.get('fixed_formula') and cfg.get('hidden'):raise ValueError('公式固伤与隐藏威力不能并用')
        moves.append(replace(s,base_accuracy=integer(values[k],0,500),**cfg))
    return tuple(moves)

def validate_effects(effects):
    for x in effects:
        validate_extra(x)
        if set(x)-EXTRA-{'op','key','amount','slot','when','target','duration','scope','exit','pierce','chance','force','requires','minimum','exclude','all_slots','preserve_deep','once','bypass_lock','rank','new_only','except_type','stage_rule','pid'}:raise ValueError('未知效果参数')
        for key in ('force','all_slots','preserve_deep','once','bypass_lock'):
            if key in x:flag(x[key])
        if 'new_only' in x:flag(x['new_only'])
        if 'rank' in x:integer(x['rank'],1,3)
        if x.get('except_type') and x['except_type'] not in set(CHART)|GODS:raise ValueError('双损排除系别错误')
        if 'exclude' in x:
            if not isinstance(x['exclude'],list):raise ValueError('排除场地须为数组')
            for f in x['exclude']:ground(f,1)
        if 'requires' in x and not isinstance(x['requires'],str):raise ValueError('标记条件错误')
        integer(x.get('minimum',1),1,65535)
        if x.get('when','命中') not in (*HOOKS,'威力计算前','威力结算后','命中','未命中','前置','后置','受击','威力受击','实扣','限伤','受到波及','破盾','复活后','固伤受击'):
            raise ValueError('效果时机错误')
        if x.get('target','对方') not in ('对方','自身','全场','监听者'):raise ValueError('目标错误')
        if 'duration' in x:integer(x['duration'],1,999)
        if 'pierce' in x:flag(x['pierce'])
        integer(x.get('chance',100),0,100)
        integer(x.get('amount',1),-99,65535)
        integer(x.get('slot',0),0,5 if x['op']=='定向伤害' else 3)
        op=x['op']
        if op=='免疫' and x.get('scope','个体') not in ('个体','同编号'):raise ValueError('免疫范围错误')
        if op=='威力增幅' and x.get('when','命中') not in ('前置','命中','未命中','威力计算前'):raise ValueError('威力增幅须在伤害前')
        if 'stage_rule' in x and (op not in ('强化','重置','倒置','锁强','解锁') or x['stage_rule'] not in STAGE_RULES):
            raise ValueError('强化例外规则错误')
        if 'pid' in x:
            if op!='复活':raise ValueError('编号筛选仅适用于场下复活')
            integer(x['pid'],1,999999)
        if op in OPS:pass
        elif op in EXTRA_OPS:validate_extension(x)
        elif op=='切换形态':
            if x.get('key') not in ('常态','觉醒','狂暴'):raise ValueError('形态错误')
        elif op in stage_core.MODIFIERS:
            if x.get('key','全部') not in (*STATS,'全部'):raise ValueError('强化项目错误')
            if op in ('隐藏强化','无视强化'):
                if op=='无视强化' and any(k in x for k in ('amount','add_stage','copy_stage')):
                    raise ValueError('无视强化固定视为零级')
                if 'amount' in x and ('copy_stage' in x or 'add_stage' in x):raise ValueError('固定等级与复制偏移不能同时指定')
                if x.get('key') not in ('攻击','防御','魔攻','魔防'):raise ValueError('隐藏强化仅适用于攻防')
                integer(x['amount'] if 'amount' in x else 0,-6,6)
            else:integer(x.get('amount',1),1,100 if op=='强化减效' else 1000)
        elif op=='清除护盾':pass
        elif op in ('压低血限','增疗','定额增疗','定额减疗','真实回血','免伤','必暴','免疫概率暴击'):
            integer(x.get('amount',1),1,100 if op=='压低血限' else 65535)
        elif op in ('异常','下只异常','沉睡','净化'):
            if x.get('key','睡眠') not in KNOWN:raise ValueError('异常名称错误')
        elif op in ('强化','重置','倒置','锁强','解锁'):
            if op in ('锁强','解锁') and x['key']=='暴击':raise ValueError('暴击等级独立于锁强')
            if x['key'] not in (*STATS,'暴击','全部'):raise ValueError('强化名称错误')
            integer(x.get('amount',1),-2 if x['key']=='暴击' else -99,2 if x['key']=='暴击' else 99)
        elif op in ('标记','消耗标记'):
            if not isinstance(x['key'],str) or not 1<=len(x['key'])<=32:raise ValueError('标记名称错误')
            integer(x.get('amount',1),1,65535)
            if 'duration' in x:integer(x['duration'],1,999)
            if x.get('scope','个体') not in ('个体','队伍','同编号'):raise ValueError('标记归属错误')
            if x.get('exit','保留') not in ('保留','来源','目标','双方'):raise ValueError('标记退场策略错误')
        elif op in CAST_OPS:cast_name(x)
        elif op=='清场':
            if x.get('key','无条件') not in ('无条件','双方有场地','均非锁定','非双锁','同类非锁定','非双指定或双锁','一致且非指定非锁','己方非指定'):raise ValueError('清场规则错误')
        elif op in ('属性闪避','旧式闪避后手','转移异常','威力增幅','定向伤害'):
            integer(x.get('amount',1),1,65535)
            if op=='属性闪避' and x.get('key') not in TYPES:raise ValueError('闪避属性错误')
            if op=='转移异常' and x.get('key') not in KNOWN:raise ValueError('转移异常错误')
            if op=='定向伤害':integer(x.get('slot',0),0,5)
        elif op in ('双损','诱导','禁锢','限换','驱逐','致盲','封锁','复活','限伤','护盾','刷新盾','回复','固伤','波及','吸血','禁疗','反转','减疗','反弹','免疫','解除封锁','凝视','免驱','解免驱','清空PP','必闪','闪避后手'):
            integer(x.get('amount',1),1,100 if op=='减疗' else 65535)
        elif op!='PP':raise ValueError('未知效果 '+op)

def defence(raw):
    d=dict(mode='持续',charges=0,immediate=False,hp=0,pp=0)
    for k,v in raw.items():
        if k=='splash_reduction':integer(v,0,100)
        if k=='pressure_fields':
            if not isinstance(v,dict) or not set(v)<={'暴晒','风林火山'} or not set(v.values())<=TYPES|{''}:raise ValueError('场地双损配置错误')
        elif k=='repeat_status' and v in ('保留','刷新'):pass
        elif k=='status_convert':flag(v)
        elif k in ('overflow_mark','revive_mark'):
            if not isinstance(v,str) or not 1<=len(v)<=32:raise ValueError('标记名称错误')
        elif k in ('pre_heal','first_cap','floor'):integer(v,0,65535)
        elif k in ('convert_effective','type_immune','cancel_weakness_low','cancel_resist_high','block_lethal','convert','no_potion','immediate','reflect','force_crit','no_crit','resist','neutral','deny_effective','reverse_type','share_charges','reversal_lock'):flag(v)
        elif k in ('percent','block','cap','override','hp','charges','crit_reduce','power_percent','power_block','fixed_percent','fixed_block','out_percent','splash_reduction'):integer(v,0,65535)
        elif k in ('convert_percent','chain_percent'):integer(v,0,100)
        elif k=='force_order':integer(v,-1,1)
        elif k=='chain_target':
            if isinstance(v,list) and len(v)==2:
                integer(v[0],0,1)
                integer(v[1],0,5)
            else:integer(v,0,5)
        elif k=='pp':integer(v,0,100)
        elif k=='transfer':integer(v,0,5)
        elif k in ('protected','potion_allow'):
            for slot in v:integer(slot,0,3)
        elif k=='invalid' and set(v)<=set(CHART)|GODS:pass
        elif k=='mode' and v in ('持续','单次','排队'):pass
        else:raise ValueError('防护参数错误 '+k)
        d[k]=v
    return d

def check_percent(n):
    if type(n) not in (int,float) or not 0<=n<=100:
        raise ValueError('概率或点数系数必须在 0 到 100 之间')


def validate_rules(cfg):
    if set(cfg)-set(default_rules())-{'sides'}:raise ValueError('未知全局规则')
    r=default_rules()|deepcopy(cfg)
    check_percent(r['crit'])
    check_percent(r['crit_step'])
    if not isinstance(r['crit_grades'],list) or len(r['crit_grades'])!=2:raise ValueError('需要两级暴击倍率')
    for n in r['crit_grades']:integer(n,0,1000)
    integer(r['crit_bonus'],-200,999)
    if len(r['wake']) not in (2,4):raise ValueError('睡眠解除率需要第 2 至 3 次两个值（兼容旧版四个值）')
    for n in r['wake']:integer(n,0,100)
    if len(r['wake'])==4:r['wake']=r['wake'][:2]
    if r['order'] not in ([0,1],[1,0]):raise ValueError('双亡顺序错误')
    flag(r['escape'])
    if len(r['potions'])>4:raise ValueError('药剂上限四种')
    for item in r['potions']:
        for key in ('hp','pp','count'):integer(item[key],0,65535)
    ground(r['field'],r['rounds'])
    if 'sides' in r:
        if not isinstance(r['sides'],(list,tuple)) or len(r['sides'])!=2:raise ValueError('场地需要两侧')
        if any(not isinstance(x,dict) or set(x)-{'name','turns'} for x in r['sides']):raise ValueError('两侧场地只接受 name 和 turns')
        board=Board(tuple(ground(**x) for x in r['sides']))
    else:board=Board((ground(r['field'],r['rounds']),)*2)
    return r,board

def configure(g,cfg):
    g.rules,g.board=validate_rules(cfg['rules'])
    g.fields=project(g.board)
    g.inventory=[deepcopy(g.rules['potions']) for _ in range(2)]
    for i,row in enumerate(cfg['teams']):
        t=g.battle.teams[i]
        for j,mate in enumerate(t.members):mate.pid=g.spec[i][j].pid
        for k,b in enumerate(row):
            p=t.members[k]
            a=initial()|deepcopy(b.get('initial',{}))
            extra=set(a)-set(initial())-{'marks','confined','restricted','next','sealed','pressure','induce','healing','expel_immune','passives','modifiers','innate','rage'}
            if extra:raise ValueError('未知初始状态 '+str(extra))
            if a['hp']!=-1:p.hp=integer(a['hp'],int(k==0),p.maximum)
            if a['shield']!=-1:p.shield=integer(a['shield'],0,65535)
            p.critical=integer(a['critical'],0,2)
            p.deep_sleep=flag(a['deep_sleep'])
            if not set(a['stages'])<=set(STATS) or not set(a['locks'])<=set(STATS):raise ValueError('强化项错误')
            p.stages={s:n for s,n in a['stages'].items() if integer(n,-6,6)}
            for key in a['locks']:t.lock_stage(key,source='初始')
            p.defence=defence(a['defence'])
            p.pid=g.spec[i][k].pid
            initial_marks=a.get('marks',[])
            if not isinstance(initial_marks,list):raise ValueError('开局印记须为数组')
            for mark in initial_marks:
                if not isinstance(mark,dict) or set(mark)-{'key','amount','scope','exit'}:
                    raise ValueError('开局印记仅支持名称、层数、归属和退场策略')
                validate_effects([dict(mark,op='标记')])
                scope=mark.get('scope','个体')
                owner=(i,k if scope=='个体' else None)
                ends=() if mark.get('exit','保留')=='保留' else ((i,k),)
                g.battle.marks.append(Mark(mark['key'],mark.get('amount',1),owner,ends,
                    source=(i,k),pid=p.pid if scope=='同编号' else None))
            if p.defence.get('share_charges'):
                key=str(p.pid)
                if key in t.shared and t.shared[key]['charges']!=p.defence['charges']:
                    raise ValueError('同编号共享复活次数须一致')
                p.pool=t.shared.setdefault(key,dict(charges=p.defence['charges']))
            if not set(a['ticks'])<=KNOWN or not set(a['immunity'])<=KNOWN:raise ValueError('未知异常')
            p.immunity=sorted(set(p.immunity)|set(a['immunity']))
            p.ticks={s:integer(n) for s,n in a['ticks'].items()}
            status_core.validate_ticks(p.ticks)
            if len(a['pp'])!=4 or len(a['blind'])!=4:raise ValueError('每只宠物需要四个技能槽')
            from pp_core import initial_values
            g.pp[i][k][:]=initial_values(g.spec[i][k].skills,a['pp'][:len(g.spec[i][k].skills)])
            m=g.memory[i][k]
            for index,effect in enumerate(a.get('modifiers',[])):
                if effect['op'] in stage_core.MODIFIERS:
                    validate_effects([effect])
                    stage_core.register(p,effect,'initial/'+str(index))
                    continue
                if effect['op'] in BUFF:
                    validate_effects([effect])
                    attach(p,effect,'initial/'+str(index))
                    continue
                if effect['op'] not in TIMED or set(effect)-{'op','key','amount','duration','scope'}:
                    raise ValueError('初始持续效果参数无效')
                validate_effects([effect])
                register(p,effect,'initial/'+str(index))
            for pid,statuses in a.get('innate',{}).items():
                if not str(pid).isdigit() or not isinstance(statuses,list) or not set(statuses)<=KNOWN:raise ValueError('编号免疫错误')
                for mate in t.members:
                    if mate.pid==int(pid):mate.immunity=sorted(set(mate.immunity)|set(statuses))
            if 'rage' in a:
                rule=dict(a['rage'],op='切换形态',key='狂暴')
                validate_effects([rule])
                if 'watch_slot' not in rule:raise ValueError('狂暴需指定监测槽')
                m['rage']=rule
            passives=a.get('passives',[])
            validate_effects(passives)
            for index,x in enumerate(passives):
                if x.get('when') not in (*HOOKS,'威力计算前','威力结算后','受击','威力受击','固伤受击','限伤','实扣','复活后','破盾','受到波及'):raise ValueError('被动触发时机错误')
                if x['op'] in ('双损','威力增幅','吸血'):raise ValueError('此效果需技能来源')
                m.setdefault('passives',[]).append(dict(x,_sid='passive',_index=index,_slot=None))
            m['blind']={str(x):n for x,n in enumerate(a['blind']) if integer(n,0,999)}
            for key in ('confined','restricted'):integer(a.get(key,0),0,999)
            if k:continue
            l=m['local']
            for key in ('confined','restricted'):getattr(g.battle,key)[i]=integer(a.get(key,0),0,999)
            t.immune=flag(a.get('expel_immune',False))
            t.next_status=a.get('next','')
            if t.next_status and t.next_status not in KNOWN:raise ValueError('入场异常错误')
            l['sealed']=[integer(x,0,3) for x in a.get('sealed',[])]
            l['pressure']=[]
            for rank,exclude in a.get('pressure',[]):
                if exclude and exclude not in set(CHART)|GODS:raise ValueError('双损排除系别错误')
                l['pressure'].append((integer(rank,1,3),exclude))
            if 'induce' in a:
                x,n=a['induce']
                g.induce(i,integer(x,0,3),integer(n,1,999))
            h=a.get('healing',{})
            g.battle.healing[i]=Healing(integer(h.get('reduction',0),0,100),flag(h.get('blocked',False)),
                 flag(h.get('reversed',False)),integer(h.get('chain',0),0,100))
    from rules215 import entry,living
    g.alive_before=living(g)
    for side in (0,1):entry(g,side)

