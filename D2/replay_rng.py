"""单轮观测适配器。仅显式开启的校正轨安装，浮动试算各自复制一份。"""
from collections import defaultdict, deque
from replay_state import SIDES, KEYS, STATUS, alias
from replay_roster import FullReplay, RosterGame


def applied(block, side, slot):
    return {STATUS[b['id']] for h in block.get('impacts', ())
            if (h['side'], h['slot']) == (SIDES[side], slot)
            for b in h.get('buffs', ()) if b.get('type') == 1 and b.get('cause') == 1
            and b['id'] in STATUS}


class Decisions:
    def __init__(self, event, post, base):
        self.base = base.copy()
        self.rows = []
        self.actions = defaultdict(deque)
        self.switches = {}
        self.current = self.pending = None
        self.used = set()
        # 仅记录可核实的终止边界。缺少续段本身不能证明该段没发动。
        self.terminal = None
        self.stopped_actor = None
        actions = [b for b in event['blocks'] if b.get('kind') == 'action']
        for b in reversed(actions):
            if b.get('skillType') == 5:
                continue
            if b.get('skillType') == 1 and b.get('miss') == 0 and b['actor']['side'] in SIDES:
                j = 1 - SIDES.index(b['actor']['side'])
                v = post.get(KEYS[j]) or {}
                slot = b['target']['slot']
                hp = [h for h in b.get('impacts', ()) if h.get('hpObserved')
                      and (h.get('side'), h.get('slot')) == (SIDES[j], slot)]
                if (b['target']['side'] == SIDES[j] and v.get('index') == slot and v.get('hp') == 0
                        and hp and hp[-1].get('hpLeft') == 0 and hp[-1].get('hpDelta', 0) < 0):
                    self.terminal = b
            break
        for b in event['blocks']:
            if b.get('kind') != 'action' or b['actor']['side'] not in SIDES:
                continue
            i = SIDES.index(b['actor']['side'])
            slot = b['actor']['slot']
            if b['skillType'] == 1:
                self.actions[i, slot, alias(b['skillId'])].append(b)
            elif b['skillType'] == 2 and slot == b['skillId']:
                # 无新增记录不能单独证明失败。仅接受完整换入快照和对应队格的空状态列表。
                v = post.get(KEYS[i])
                if '混乱' in applied(b, i, slot):
                    self.switches[i, slot] = b, True
                elif (v and v['index'] == slot and v.get('buffs') == []
                      and any(h['side'] == SIDES[i] and h['slot'] == slot and h.get('buffs') == []
                              and not h.get('immunities') for h in b.get('impacts', ()))
                      and not any('混乱' in applied(x, i, slot) for x in event['blocks'])):
                    self.switches[i, slot] = b, False

    def record(self, b, kind, reason, natural, observed, random):
        if observed is None:
            return natural
        outcome = '改判' if random and natural != observed else '同向' if random else (
            '规则冲突' if natural != observed else '确定一致')
        self.rows.append(dict(self.base,块=b['block'],方=b['actor']['side'],队格=b['actor']['slot'],
                              技能=b['skillId'] if b['skillType']==1 else '换宠',
                              类别=kind,依据=reason,原判=natural,观测=observed,处理=outcome))
        return observed if random else natural

    def accuracy(self, c, info):
        key = c.i, c.a.active + 1, c.s.sid
        blocks = self.actions[key]
        self.current = None
        if not blocks:
            return
        b = blocks.popleft()
        if c.s.targets_enemy and (b['target']['side'], b['target']['slot']) != (SIDES[c.j], c.d.active+1):
            return
        self.current = b
        if b.get('miss') not in (0,1):
            return
        p = info.get('probability', 0)
        random = 0 < p < 1 and info.get('draw') is not None
        reason = info['reason']
        if 'probability' in info and not random:
            reason += f' {p:.0%}'
        hit = self.record(b, '命中', reason, info['hit'], not b['miss'], random)
        if (b is self.terminal and hit and c.s.targets_enemy and c.i != c.j):
            self.stopped_actor = (c.i, c.a.active, c.d.active)
        if hit != info['hit']:
            info.update(hit=hit, evaded=not hit, display_miss=not hit)

    def critical(self, c, chance, natural):
        b = self.current
        # 录像只有动作级标志，不能分配给多段或把未命中当作未暴击。
        if (not b or b.get('miss') != 0 or b.get('critical') not in (0,1)
                or c.s.hits > 1 or b['block'] in self.used):
            return natural
        self.used.add(b['block'])
        reason = '必暴或概率封顶' if chance == 100 else '免暴或零概率' if not chance else '普通暴击'
        return self.record(b, '暴击', reason, natural, bool(b['critical']), 0 < chance < 100)

    def fixed(self, out):
        # 两种固伤分支提前返回，不经过普通暴击抽样。
        b = self.current
        if (b and b.get('miss') == 0 and b.get('critical') in (0,1)
                and b['block'] not in self.used and out.get('critical') is False
                and (out.get('power_to_fixed') or 'formula_fixed' in out)):
            reason = '威力转固伤' if out.get('power_to_fixed') else '公式固伤'
            self.record(b,'暴击',reason,False,bool(b['critical']),False)
            self.used.add(b['block'])

    def switch_fog(self, g, i, natural):
        slot = g.battle.teams[i].active + 1
        pair = self.switches.pop((i, slot), None)
        if not pair or '混乱' in g.battle.teams[i].front.ticks:
            return natural
        b, seen = pair
        if g.immune(i,'混乱'):
            self.record(b, '混乱', '换入免疫', False, seen, False)
            return natural
        self.pending = b if seen else None
        return self.record(b, '混乱', '主动换入迷雾80%', natural, seen, True)

    def status_result(self, g, i, k, result):
        b = self.pending if self.pending and k == '混乱' else self.current
        self.pending = None
        if b and result == '免疫' and k in applied(b, i, g.battle.teams[i].active+1):
            self.record(b, k, '异常免疫', False, True, False)


class StatusStream:
    """原流照常消耗，只接受技能自身明确的单一异常选择。"""
    def __init__(self, g, rng):
        self.g, self.rng = g, rng

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return getattr(object.__getattribute__(self, 'rng'), name)

    def __copy__(self):
        from copy import copy
        return copy(self.rng)

    def choice(self, seq):
        natural = self.rng.choice(seq)
        c = getattr(self.g, '_active_cast', None)
        hook = self.g.decision_hook
        b = hook.current
        if (c and b and c.s.sid == alias(b['skillId']) and c.i != c.j
                and (b['target']['side'],b['target']['slot']) == (SIDES[c.j],c.d.active+1)
                and len(seq)>1 and all(isinstance(x,str) and x in STATUS.values() for x in seq)
                and len(set(seq))>1):
            options = applied(b,c.j,c.d.active+1).intersection(seq)
            if len(options)==1:
                return hook.record(b,'异常选择','单源状态选择',natural,options.pop(),True)
        return natural


class ObservedGame(RosterGame):
    def delay_follow(self, i, slot):
        if super().delay_follow(i, slot):
            return True
        hook = getattr(self, 'decision_hook', None)
        if hook is None or hook.stopped_actor != (i, self.battle.teams[i].active,
                                                   self.battle.teams[1-i].active):
            return False
        # 已执行的主段保留模拟扣血，单独记录未发动的后续槽，不覆盖阵亡差异。
        b = hook.terminal
        hook.rows.append(dict(hook.base, 块=b['block'], 方=SIDES[i], 队格=b['actor']['slot'],
                              技能=self.info(i)[0].skills[slot-1].sid, 类别='续段',
                              依据='录像目标阵亡，后续无发动块', 原判=True, 观测=False, 处理='延后'))
        return True

    def apply_status(self, i, k, *args, **kwargs):
        result = super().apply_status(i,k,*args,**kwargs)
        hook = getattr(self,'decision_hook',None)
        if hook:
            hook.status_result(self,i,k,result)
        return result

    def resolve(self,*args,**kwargs):
        hook = getattr(self,'decision_hook',None)
        if not hook:
            return super().resolve(*args,**kwargs)
        old = hook.current
        hook.current = None
        try:
            out = super().resolve(*args,**kwargs)
            hook.fixed(out)
            return out
        finally:
            hook.current = old


class ObservedReplay(FullReplay):
    game_type = ObservedGame

    def advance(self, commands):
        g = self.g
        hook = getattr(g,'decision_hook',None)
        if hook is None:
            return super().advance(commands)
        raw = g.rng
        try:
            g.rng = StatusStream(g,raw)
            return super().advance(commands)
        finally:
            g.rng = raw
            del g.decision_hook
