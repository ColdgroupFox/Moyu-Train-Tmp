from pathlib import Path
import sqlite3,json,hashlib,csv,argparse
from contextlib import closing

ROOT=Path(__file__).resolve().parent
RULES=[
 ('Move.cast',[42,43,44,45,90],'命中与致盲','必中覆盖，独立必中项，未定命中需观测','部分'),
 ('Move.choose',[76,77,78,85,86],'技能资源','免删、诱导、双损。封锁由外部给定','部分'),
 ('recipient',[92,93,98],'效果改向','单项反弹及穿透','部分'),
 ('apply_status',[46,53,73,95],'免疫与净化','按目标及指定异常核对','部分'),
 ('advance',[29,31,37],'技能回合','按后续出招实际次数递减','部分'),
 ('Board',[55,56,93,94,95],'双方场地','同类覆盖及非对称局部查询，优先于旧双槽假设','部分'),
 ('decision',[46,47,48,49,50],'控制概率复核','显式百分位或实测结果，睡眠自然解除概率未知','参考'),
 ('Fields.add_status',[46,47,53],'互斥替换','两个互斥组及独立束缚，重复施加不推定','部分'),
 ('review_round',[25,27,28,34,35,37],'中断与行动记录','复算给定事件，区分取消、屏蔽与实际发动','部分'),
 ('replacement',[34,35,49],'阵亡补位','按观测到的控制生效及驱逐标记复核','部分'),
 ('Subject.change',[51,73,74,75],'强化变更','普通增减、重置、倒置、锁强、负面免疫与首次异常。暴击和特例未纳入','部分'),
 ('status_event',[27,48,49,50,70],'异常结算','七类计数与扣血。控制概率和行动取消待核','部分'),
 ('compare',[25,49,50,52,53],'束缚修正','对已生效的束缚向上取整。速度输入须已修正','部分'),
 ('Fields',[52,53,55,56],'场地状态','双槽计时、锁定、圣光、血月','部分'),
 ('field_power',[52,53,54,56],'场地威力修正','单项修正，多重组合待核','部分'),
 ('received',[66,67,68,69,70],'分段复算','输出改写、比例、格挡、护盾、限伤、转移、保留精力','部分'),
 ('inspect_round',[25,26,27],'事件追踪','按已裁定顺序复算，记录每阶段精力','研究工具'),
 ('stat',[13,24],'能力值','努力先除四取整，最终值向下取整。非满级中间取整待核','教材推导'),
 ('boosted',[51],'五项强化','仅适用于攻防、魔攻魔防和速度，保留分数精度','教材推导'),
 ('damage',[24,60],'理论威力伤害','显式输入克制、波动与暴击。无减免、限伤、额外倍率','教材公式'),
 ('spend',[25,54],'选招扣费','龙阵仅处理额外扣费。剩余一点时是否可选待核','教材推导'),
 ('order',[25,26,52,53],'行动顺序','同先手取速度能力值。完全同速、冲突和越界返回未知','教材推导'),
 ('sequence',[25,26,27],'回合事件','按行动列出事件。多回合按格号排序。中断和换人由外部裁定','事件模板'),
 ('status_loss',[27,48],'异常单次理论扣血','烧伤、中毒、剧毒、寄生。免疫、首次降攻与吸收另行结算','部分'),
 ('replace_field',[55,56],'场地覆盖','天气环境独立传入。只处理常规覆盖和锁定','部分'),
 ('after_action',[27],'血脉触发时机','每次行动后提供事件，具体血脉条件与数值需论坛逐条核实','事件模板')]
def export(dbpath,out):
    out.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        q="""WITH items AS (
        SELECT pet,pet_id,'技能' category,skill item,skill_id id FROM skills
        UNION ALL SELECT t.pet,p.pet_id,'血脉',t.bloodline,t.talent_id FROM talents t JOIN pets p USING(pet))
        SELECT i.*,min(e.floor_seen) floor,min(e.line_seen) start,max(e.line_seen) end,count(e.line_seen) clues,
        CASE WHEN EXISTS(SELECT 1 FROM review r WHERE r.pet=i.pet) THEN '归属待核'
        WHEN i.category='技能' AND i.id=3914 AND i.pet_id=3407 THEN '局部示例' ELSE '待逐条核实' END state
        FROM items i LEFT JOIN evidence e USING(pet,category,item)
        GROUP BY i.pet,i.category,i.item ORDER BY i.pet_id,i.category,i.id"""
        rows=[dict(x) for x in db.execute(q)]
        if len(rows)!=957 or sum(x['clues'] for x in rows)!=4368:raise ValueError('D1 范围或线索数变化')
        sample=next(r for r in rows if r['state']=='局部示例')
        source=dict(db.execute('select * from skills where pet_id=3407 and skill_id=3914').fetchone())
        if source['base_source']!='Moyu' or source['effect_source']!='论坛':raise ValueError('来源异常')
        case=[dict(x) for x in db.execute("select skill_id,skill,priority from skills where pet='伊西希斯' and skill_id in (3382,3380,3379) order by skill_id")]
        if len(case)!=3:raise ValueError('教材样例映射待核')
    with (out/'coverage.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    data=dict(version='D2.3',db_sha256=hashlib.sha256(dbpath.read_bytes()).hexdigest(),
        textbook='初等洛学，PDF 文件页码',rules=[dict(key=k,pages=p,topic=t,scope=s,status=v) for k,p,t,s,v in RULES],
        practical=dict(source='初等天梯实战教材1.2 PDF 第75页',topic='伊西希斯配招中的三招，固定其他修正为零后比较面板先手',moves=case),
        pilot=dict(**sample,ready_for_training=False,guaranteed_hit=True,execution='按阶段查阅，不可按数组顺序执行',source='https://17roco.gamebbs.qq.com/forum.php?mod=viewthread&tid=152843',lines=[1651,1657],base={k:source[k] for k in ('pp_max','power','priority','kind')},
        effects=[
        dict(line=1652,phase='resolve',target='opponent.all',op='pp_delta',amount=-1),
        dict(line=1652,phase='resolve',target='self.other',op='pp_delta',amount=1),
        dict(line=1653,phase='on_negative_transfer',target='self.current',op='pp_delta',amount=1,implemented=False),
        dict(line=1656,phase='before_neighbor_check',target='team',op='stage_transfer',condition='存活厄影队友存在且自身魔攻等级小于2',self_ma=1,ally_ma=-1,implemented=False),
        dict(line=1654,phase='neighbor_check',target='field',op='conditional_field_or_evasion',condition='相邻存活队友有负面',field='乐园',rounds=4,exclude='魔防',count='1+各相邻存活队友负面项数之和',otherwise_evasion=-1,implemented=False),
        dict(line=1655,phase='before_power',target='opponent',op='before_power',inputs=['positive_count_after','boosted_magic'],requires='调用方提供前序结算后的状态'),
        dict(line=1655,phase='conditional',target='opponent.all',op='extra_pp_loss',amount=-1,condition='前序结算后对手正面强化项数至少3',implemented=False),
        dict(line=1655,phase='final',target='neighbors',op='cleanse',condition='前序结算后对手正面强化项数至少3',implemented=False)]))
    (out/'rules.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    return data
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--db',type=Path,default=ROOT.parent/'output/ladder.sqlite')
    args=a.parse_args()
    export(args.db,ROOT/'results')

