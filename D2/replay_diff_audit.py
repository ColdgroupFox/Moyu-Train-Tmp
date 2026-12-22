"""全回合连续录像 Diff 自动抓 Bug 机。

逐回合同步官方天梯录像前态，用本地 LadderGame 引擎执行双方动作，
自动比对场地、强化、PP 净变化、变化技回血、变化技固伤 5 大维度差异，
按 (类别, 宠物, 技能) 聚合输出 Top 嫌疑清单。
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import zipfile

from extensions214 import Board, ground, project
import ladder
import pets as pet_reg
import replay_p83 as q
import replay_p9_calibrate as p9
from replay_state import alias

_WEATHER_ID_TO_FIELD = {
    1: '暴晒', 2: '阴雨', 3: '冰雹', 4: '雷暴', 5: '暗黑城', 6: '疾风',
    7: '梦境', 8: '瘴气', 9: '沃土', 10: '龙阵', 11: '化境', 13: '血月', 14: '迷宫',
    15: '铁壁', 16: '芬芳', 17: '迷雾', 18: '陨石', 19: '海市蜃楼', 20: '星云', 21: '锁定',
    22: '曙光', 23: '风林火山', 24: '乐园',
    100: '',
}
_STAGE_NAMES = ('攻击', '防御', '魔攻', '魔防', '速度', '命中', '闪避')


def _load_archive(path: Path):
    """加载录像压缩包：优先 manifest.json，缺省时自动按 stem 配对 .jsonl + .evidence.json。"""
    raw = {}
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if 'manifest.json' in names:
            docs = q.p.raw.exported_attachments(path, raw)
            return docs, raw, 0, None

        import tempfile
        td = tempfile.TemporaryDirectory()
        td_path = Path(td.name)
        ev_map = {Path(n).stem.removesuffix('.evidence'): n for n in names if n.endswith('.evidence.json')}
        jl_map = {Path(n).stem: n for n in names if n.endswith('.jsonl')}
        docs = {}
        skipped = 0
        for stem, jl_name in sorted(jl_map.items()):
            ev_name = ev_map.get(stem)
            if not ev_name:
                skipped += 1
                continue
            try:
                ev_doc = json.loads(zf.read(ev_name))
                jl_bytes = zf.read(jl_name)
                if len(ev_doc.get('events', [])) < 3 or len(jl_bytes.splitlines()) < 3:
                    skipped += 1
                    continue
                jl_file = td_path / f'{stem}.jsonl'
                jl_file.write_bytes(jl_bytes)
                docs[stem] = ev_doc
                raw[stem] = jl_file
            except Exception:
                skipped += 1
        return docs, raw, skipped, td



def _augment_cats_with_p13(pets_cat, skills_cat):
    """将 replay_p13_metadata.json 中缺失于 ladder.sqlite 的 12 只老宠与技能补入只读映射。"""
    meta_path = Path(__file__).resolve().parent / 'replay_p13_metadata.json'
    if not meta_path.exists():
        return pets_cat, skills_cat
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    p_out = dict(pets_cat)
    s_out = dict(skills_cat)
    moves = meta.get('moves', {})
    for pid_s, sp in meta.get('species', {}).items():
        pid = int(pid_s)
        if pid not in p_out:
            p_out[pid] = {'pet_id': pid, 'pet': sp['name']}
    for sid_s, mv in moves.items():
        sid = int(sid_s)
        for pid in p_out:
            if (pid, sid) not in s_out:
                dt = int(mv.get('damageType', 3))
                kind = '变化' if dt == 3 else ('物理' if dt == 1 else '魔法')
                s_out[(pid, sid)] = {'skill': mv['name'], 'kind': kind}
    pid_by_name = {info['pet']: pid for pid, info in p_out.items() if 'pet' in info}
    for pname, pl in pet_reg.REGISTRY.items():
        pid = pid_by_name.get(pname)
        if pid is None:
            continue
        for sid, em in getattr(pl, 'extra_skill_meta', {}).items():
            if (pid, sid) not in s_out:
                s_out[(pid, sid)] = {'skill': em['skill'], 'kind': em.get('kind', '')}
    return p_out, s_out



def _infer_match_talents(ctxs, obs, talent_stats=None):
    """从录像可观测结果只读推断双血脉宠物血脉（塞勒姆 118/119、琴澜鸣鹤 57/98）。"""
    ctx_by_r = {n: view for n, view, _, _ in ctxs if view}
    votes = defaultdict(Counter)
    prev_pid = {0: None, 1: None}
    for n, view, _, _ in ctxs:
        if not view:
            continue
        cf = view.get('clientField') or {}
        cur_wid = int(cf.get('weatherId') or 0) if cf.get('visible') else 0
        # 琴澜鸣鹤 (3266) 入场血脉特征：57 猎手入场置 +1 优势攻 / +1 速；98 鹤鸣九皋入场保持全 0
        for si, skey in ((0, 'clientOwn'), (1, 'clientRival')):
            vs = view.get(skey) or {}
            pid = vs.get('id')
            if pid == 3266 and pid != prev_pid[si]:
                stg = [int(x) for x in (vs.get('stages') or [0] * 7)[:7]]
                if (stg[0] >= 1 or stg[2] >= 1) and stg[4] >= 1:
                    votes[(si, 3266)][57] += 1
                elif n > 1 and not any(stg):
                    votes[(si, 3266)][98] += 1
            prev_pid[si] = pid

        ev = obs.get(n)
        if not ev:
            continue
        for b in ev.get('blocks', []):
            if b.get('kind') != 'action' or b.get('skillType') != 1 or b.get('miss'):
                continue
            si = 0 if b['actor']['side'] == 'self' else 1
            vs = view.get('clientOwn' if si == 0 else 'clientRival') or {}
            pid = vs.get('id')
            sid = b.get('skillId')
            # 塞勒姆 (3362) 主动施放变化技 (3810/3811)：优先读取本动作块的 weather 字段（20->118，非锁定下 0/100->119）；若动作块缺该字段则回退至下回合 clientField
            if pid == 3362 and sid in (3810, 3811):
                if 'weather' in b and b.get('weather') is not None:
                    bw = int(b['weather'])
                    if bw == 20:
                        votes[(si, 3362)][118] += 2
                    elif cur_wid != 21 and bw in (0, 100):
                        votes[(si, 3362)][119] += 1
                else:
                    nxt = ctx_by_r.get(n + 1)
                    if nxt:
                        ncf = nxt.get('clientField') or {}
                        n_wid = int(ncf.get('weatherId') or 0) if ncf.get('visible') else 0
                        if n_wid == 20:
                            votes[(si, 3362)][118] += 1
                        elif n_wid in (0, 100):
                            votes[(si, 3362)][119] += 1
    inferred = {}
    for (si, pid), vc in votes.items():
        # 对塞勒姆若任意一次明确观测到 weather==20，直接锁定 118（防对手/天气失败干扰）
        if pid == 3362 and vc.get(118, 0) > 0:
            best_tid = 118
        else:
            best_tid, best_cnt = vc.most_common(1)[0]
            if best_cnt <= 0:
                continue
        inferred[(si, pid)] = best_tid
        if talent_stats is not None:
            talent_stats[f'推断:{pid}->{best_tid}'] += 1
    return inferred


def _panel_ev(panel):
    """协议快照为攻、防、魔攻、魔抗、速、精力。裸模拟面板沿用精力在首。"""
    ev = tuple(int(x) for x in panel['efforts'])
    # 己方 contexts 用 matched 标记，反向配对直接保留 ownTeamSnapshot。
    if panel.get('source') == 'ownTeamSnapshot' or panel.get('matched'):
        return ev[-1:] + ev[:-1]
    return ev


def _build_match_rosters(ctxs, obs, pets_cat, skip_reasons=None, talent_stats=None, panel_stats=None, opening=None, rival_panels=None, battle_bonuses=False, slot_to_idx_out=None):
    """预扫描整局录像，还原双方出场宠物阵容与实测使用技能。"""
    side_pets = {0: [], 1: []}
    side_entries = {0: [], 1: []}  # [(obs_slot_or_None, pid), ...]
    seen_slots = {0: set(), 1: set()}
    used_sids = {0: defaultdict(list), 1: defaultdict(list)}
    used_sids_by_slot = {0: defaultdict(list), 1: defaultdict(list)}
    observed_slot_order = {0: {}, 1: {}}
    observed_slot_order_by_slot = {0: {}, 1: {}}
    panel_hp = {}
    panel_hp_by_slot = {}
    panel_full = {}
    bonuses = {}
    bonuses_by_slot = {}
    unawakened = {}
    unawakened_by_slot = {}
    inferred_talents = _infer_match_talents(ctxs, obs, talent_stats=talent_stats)
    inferred_talents_by_slot = {}

    # 按开局真实站位保留未登场的相邻队友（支持同队重复 pid 按槽位区分）。
    for si, side in enumerate(('self', 'rival')):
        team = (opening or {}).get('teams', {}).get(side, {})
        members = team.get('pets', [])
        for pet in sorted(members, key=lambda x: x.get('slot') or 0):
            pid = pet.get('id')
            obs_slot = pet.get('slot') or None
            if not pid:
                continue
            if obs_slot is not None:
                if obs_slot in seen_slots[si]:
                    continue
                seen_slots[si].add(obs_slot)
            elif pid in side_pets[si]:
                continue
            if pid not in side_pets[si]:
                side_pets[si].append(pid)
            side_entries[si].append((obs_slot, pid))
            if battle_bonuses:
                # 与 replay_lineup.build 同口径，录制的是背包面板。精力上限已含加成，守护兽不加速。
                from replay_lineup import gear
                equipment = gear(pet) if pet.get('equipment') else Counter()
                guardian = team.get('guardian') or {}
                bmap = {
                    attr: equipment[code] + (guardian.get(gkey) or 0)
                    for code, attr, gkey in ((1, 'attack', 'attack'), (2, 'defense', 'defense'),
                                             (3, 'magic', 'magic'), (4, 'resist', 'magicDefense'))
                }
                bonuses[si, pid] = bmap
                if obs_slot is not None:
                    bonuses_by_slot[si, obs_slot] = bmap
            # 以录像明示的分支为准；缺失或未识别的编号才沿用动作推断。
            blood = pet.get('blood') or {}
            tid = blood.get('id')
            if tid in {3266: (57, 98), 3362: (118, 119), 3262: (99, 100), 3172: (78, 79), 3092: (46, 48), 3152: (52, 81), 3138: (6, 61, 62), 3226: (55, 66, 88), 3294: (6, 71)}.get(pid, ()):
                inferred_talents[si, pid] = tid
                if obs_slot is not None:
                    inferred_talents_by_slot[si, obs_slot] = tid
                if talent_stats is not None:
                    talent_stats[f'开局:{pid}->{tid}'] += 1
            if tid and int(tid) > 0 and blood.get('level') == 0:
                unawakened[si, pid] = True
                if obs_slot is not None:
                    unawakened_by_slot[si, obs_slot] = True
            if pet.get('maxHp'):
                hpv = int(pet['maxHp'])
                panel_hp[pid] = max(panel_hp.get(pid, 0), hpv)
                if obs_slot is not None:
                    panel_hp_by_slot[si, obs_slot] = max(panel_hp_by_slot.get((si, obs_slot), 0), hpv)
            ids = [sk['id'] for sk in pet.get('skills') or [] if sk.get('id')]
            if len(ids) == 4:
                observed_slot_order[si][pid] = ids
                if obs_slot is not None:
                    observed_slot_order_by_slot[si][obs_slot] = ids

    for n, view, panel, _ in ctxs:
        if not view:
            continue
        if panel:
            for (slot, pid), pinfo in panel.items():
                if pinfo.get('bagMaxHp'):
                    panel_hp[pid] = max(panel_hp.get(pid, 0), int(pinfo['bagMaxHp']))
                if pinfo.get('panelSpeed'):
                    panel_full[slot, pid] = dict(pinfo)
                    panel_full[pid] = dict(pinfo)
        for si, skey in ((0, 'clientOwn'), (1, 'clientRival')):
            vs = view.get(skey)
            if not vs:
                continue
            pid = vs['id']
            obs_slot = vs.get('index') or None
            if obs_slot is not None:
                if obs_slot not in seen_slots[si] and pid not in side_pets[si]:
                    seen_slots[si].add(obs_slot)
                    side_entries[si].append((obs_slot, pid))
            elif pid not in side_pets[si]:
                side_entries[si].append((None, pid))
            if pid not in side_pets[si]:
                side_pets[si].append(pid)
            if vs.get('maxHp'):
                hpv = int(vs['maxHp'])
                panel_hp[pid] = max(panel_hp.get(pid, 0), hpv)
                if obs_slot is not None:
                    panel_hp_by_slot[si, obs_slot] = max(panel_hp_by_slot.get((si, obs_slot), 0), hpv)
            v_skills = vs.get('skills') or []
            if len(v_skills) >= 4:
                ordered_ids = [int(sk['id']) for sk in v_skills if sk.get('id')]
                if len(ordered_ids) >= 4:
                    if pid not in observed_slot_order[si]:
                        observed_slot_order[si][pid] = ordered_ids[:4]
                    if obs_slot is not None and obs_slot not in observed_slot_order_by_slot[si]:
                        observed_slot_order_by_slot[si][obs_slot] = ordered_ids[:4]
        ev = obs.get(n)
        if not ev:
            continue
        for b in ev.get('blocks', []):
            if b.get('kind') == 'action' and b.get('skillType') == 1:
                si = 0 if b['actor']['side'] == 'self' else 1
                vs = view.get('clientOwn' if si == 0 else 'clientRival')
                if not vs:
                    continue
                pid = vs['id']
                obs_slot = b['actor'].get('slot') or vs.get('index') or None
                sid = alias(b.get('skillId'))
                if sid and sid not in used_sids[si][pid]:
                    used_sids[si][pid].append(sid)
                if sid and obs_slot is not None and sid not in used_sids_by_slot[si][obs_slot]:
                    used_sids_by_slot[si][obs_slot].append(sid)

    teams = {}
    pid_to_slot = {0: {}, 1: {}}
    for si in (0, 1):
        row = []
        for obs_slot, pid in side_entries[si][:6]:
            pinfo = pets_cat.get(pid)
            if not pinfo:
                if skip_reasons is not None:
                    skip_reasons[f'未知pid:{pid}'] += 1
                continue
            pname = pinfo['pet']
            if pname not in pet_reg.REGISTRY:
                if skip_reasons is not None:
                    skip_reasons[f'未注册插件:{pname}({pid})'] += 1
                continue
            pl = pet_reg.get_plugin(pname)
            allowed = pl.allowed_skills()
            obs_order = (
                observed_slot_order_by_slot[si].get(obs_slot)
                if obs_slot is not None else None
            ) or observed_slot_order[si].get(pid)
            if obs_order:
                mapped_obs = [alias(rs) for rs in obs_order]
                if all(ms in allowed for ms in mapped_obs) and len(set(mapped_obs)) == len(mapped_obs):
                    skills = mapped_obs
                else:
                    skills = list(pl.default_skills)
            else:
                skills = list(pl.default_skills)
            s_used = (
                used_sids_by_slot[si].get(obs_slot)
                if obs_slot is not None and used_sids_by_slot[si].get(obs_slot)
                else used_sids[si][pid]
            )
            for raw_sid in s_used:
                mapped = alias(raw_sid)
                if mapped in allowed and mapped not in skills:
                    for idx in range(len(skills) - 1, -1, -1):
                        if alias(skills[idx]) not in s_used:
                            skills[idx] = mapped
                            break
            tid = (
                inferred_talents_by_slot.get((si, obs_slot))
                if obs_slot is not None else None
            )
            if tid is None:
                tid = inferred_talents.get((si, pid))
            if tid is None and pid == 3362 and talent_stats is not None:
                talent_stats['默认:3362->118'] += 1
            try:
                f = ladder.load(pname, skills=tuple(skills), talent_id=tid)
            except Exception as exc:
                if skip_reasons is not None:
                    skip_reasons[f'加载失败:{pname}({type(exc).__name__}:{exc})'] += 1
                continue
            rep = {}
            hpv = panel_hp_by_slot.get((si, obs_slot)) if obs_slot is not None else None
            if not hpv:
                hpv = panel_hp.get(pid)
            if hpv and hpv > 0:
                rep['hp'] = hpv
            if (unawakened_by_slot.get((si, obs_slot)) if obs_slot is not None else False) or (obs_slot is None and unawakened.get((si, pid))):
                rep['awake'] = False
            panels = panel_full if si == 0 else (rival_panels or {})
            pf = panels.get((obs_slot, pid)) or panels.get(pid)
            if pf:
                for src_k, dst_k in (
                    ('panelSpeed', 'speed'),
                    ('panelAttack', 'attack'),
                    ('panelDefense', 'defense'),
                    ('panelMagic', 'magic'),
                    ('panelMagicDefense', 'resist'),
                ):
                    if pf.get(src_k) and int(pf[src_k]) > 0:
                        rep[dst_k] = int(pf[src_k])
                if pf.get('efforts') and len(pf['efforts']) == 6:
                    rep['ev'] = _panel_ev(pf)
                if panel_stats is not None:
                    panel_stats['panel_loaded' if si == 0 else 'paired_rival'] += 1
            elif panel_stats is not None:
                panel_stats['default_fallback'] += 1
            bmap = bonuses_by_slot.get((si, obs_slot)) if obs_slot is not None else None
            if bmap is None:
                bmap = bonuses.get((si, pid), {})
            for attr, bonus in bmap.items():
                rep[attr] = rep.get(attr, getattr(f, attr)) + bonus
            if rep:
                f = ladder.replace(f, **rep)
            sim_idx = len(row)
            pid_to_slot[si].setdefault(pid, sim_idx)
            if slot_to_idx_out is not None and obs_slot is not None:
                slot_to_idx_out[si][obs_slot] = sim_idx
            row.append(f)
        teams[si] = row
    return teams, pid_to_slot


def _sync_board_silent(g, cf):
    """静默同步官方场地快照，不触发 on_board_change（避免伪造塞勒姆歌数/旋律变化）。"""
    g.board = g.board.clear('无条件')
    g.expired = g.expired.clear('无条件')
    if cf.get('visible') and int(cf.get('weatherLeft') or 0) >= 2:
        fname = _WEATHER_ID_TO_FIELD.get(cf.get('weatherId'))
        if fname is None:
            fname = (cf.get('name') or '').removesuffix('天气').removesuffix('环境')
        if fname:
            new = ground(fname, int(cf['weatherLeft']) - 1)
            g.board = Board((new, new))
    g.fields = project(g.board)


def _apply_guards_to_active(g, side, view_side, guard_turns_default=6):
    """将快照护盾写入当前上场槽位 team.active（修正 p9 固定写入 slot 0 的偏差）。"""
    team = g.battle.teams[side]
    loc = g.memory[side][team.active].setdefault('local', {})
    pet = g.info(side)[0]
    for gd in view_side.get('guards', []):
        gsid = gd.get('skillId')
        key = p9._GUARD_SUSTAIN_KEY.get(gsid)
        if key:
            turns = int(gd.get('turns') or guard_turns_default)
            p9.sustain(loc, key, max(1, turns), 0, g.turn)
            if gsid == 2646:
                loc['anyue_mode'] = 'mag_to_phys' if pet.defense >= pet.resist else 'phys_to_mag'
            elif gsid == 2622 and pet.name == '雪莉再生机' and loc.get('shelly_overdrive', -1) < g.turn:
                slot_2622 = next((idx for idx, s in enumerate(pet.skills) if s.sid == 2622), None)
                if slot_2622 is not None and gd.get('turns'):
                    p9.sustain(loc, 'shelly_overdrive', max(1, int(gd['turns'])), slot_2622, g.turn)


def _after_items(view, previous):
    """只用上轮最后一次可见道具回复修复同槽仍停在用药前的快照。"""
    updates = {}
    for block in previous.get('blocks', []):
        for imp in block.get('impacts', []):
            if not imp.get('hpObserved'):
                continue
            actor = block.get('actor') or {}
            slot = imp.get('slot')
            if slot == 0 and imp.get('side') == actor.get('side'):
                slot = actor.get('slot')
            key = (imp.get('side'), slot)
            updates.pop(key, None)
            if block.get('skillType') == 3 and imp.get('hpDelta', 0) > 0:
                updates[key] = imp
    result = dict(view)
    for side, field in [('self', 'clientOwn'), ('rival', 'clientRival')]:
        pet = view.get(field) or {}
        imp = updates.get((side, pet.get('index')))
        if imp and pet.get('hp') == imp['hpLeft'] - imp['hpDelta'] and imp['hpLeft'] <= pet['maxHp']:
            result[field] = dict(pet, hp=imp['hpLeft'])
    return result


def _resolve_sim_slot(si, vs, pid_to_slot, slot_to_idx=None):
    """优先使用录像 1-based 槽位解析模拟器索引（兼容同队重复 pid），缺省回退 pid。"""
    if slot_to_idx is not None:
        obs_slot = vs.get('index')
        if obs_slot is not None and obs_slot in slot_to_idx[si]:
            return slot_to_idx[si][obs_slot]
    return pid_to_slot[si].get(vs['id'])


def _sync_round_state(g, view, pid_to_slot, round_no=None, bench_state=None, slot_to_idx=None):
    """将官方可观测前态同步到本地 LadderGame（静默同步场地，保留跨回合隐藏状态）。"""
    entered_sides = []
    for si, skey in ((0, 'clientOwn'), (1, 'clientRival')):
        vs = view.get(skey)
        if not vs:
            return False
        slot = _resolve_sim_slot(si, vs, pid_to_slot, slot_to_idx)
        if slot is None:
            return False
        team = g.battle.teams[si]
        if team.active != slot:
            old = team.active
            old_mem = g.memory[si][old]
            if bench_state is not None:
                bench_state[(si, old)] = {
                    'hp': team.members[old].hp,
                    'shadow': bool(old_mem.get('shadow')),
                    'dead': team.members[old].hp <= 0,
                }
            team.active = slot
            g.enter(si, old, g.turn)
            entered_sides.append((si, old))
        front = team.front
        front.maximum = max(1, int(vs['maxHp']))
        front.hp = min(front.maximum, max(0, int(vs['hp'])))
        stages = vs.get('stages') or [0] * 8
        # R1 开局且官方快照全为 0 时，保留 LadderGame.__init__ 已结算的开场入场血脉强化（如安麦伦 88 毒绞）
        keep_r1_entry = (round_no == 1 and g.turn == 0 and not any(int(x) for x in stages[:7]) and bool(front.stages))
        _saved_r1_stages = dict(front.stages) if keep_r1_entry else None
        if not keep_r1_entry:
            front.stages.clear()
            for idx, st_name in enumerate(_STAGE_NAMES):
                val = int(stages[idx])
                if val:
                    front.stages[st_name] = max(-6, min(6, val))
        if len(stages) >= 8 and stages[7]:
            front.critical = max(0, min(2, int(stages[7])))
        _apply_guards_to_active(g, si, vs)
        if _saved_r1_stages is not None:
            front.stages = _saved_r1_stages
        if bench_state is not None:
            # 回写已观测场下队友的真实存活 / 厄影状态，避免跨回合漂移
            for b_slot in range(len(team.members)):
                if b_slot == team.active:
                    continue
                bs = bench_state.get((si, b_slot))
                if not bs:
                    continue
                if bs.get('dead'):
                    team.members[b_slot].hp = 0
                elif bs.get('hp') is not None:
                    team.members[b_slot].hp = max(0, min(team.members[b_slot].maximum, int(bs['hp'])))
                if bs.get('shadow'):
                    g.memory[si][b_slot]['shadow'] = True
                if bs.get('speed_neg') and not bs.get('dead') and team.members[b_slot].stages.get('速度', 0) >= 0:
                    team.members[b_slot].stages['速度'] = -1

    _sync_board_silent(g, view.get('clientField') or {})
    # 先同步双方与场地，供回溯类血脉记录。只补隐藏态，不重复叠加前态已含的强化。
    for si, old_slot in entered_sides:
        plugin = pet_reg.get_plugin(g.info(si)[0].name)
        if plugin is not None:
            front = g.battle.teams[si].front
            observed = front.stages.copy()
            plugin.on_round_end_team(g, si, old_slot)
            front.stages.clear()
            front.stages.update(observed)
    # 若双方官方前排均存活，重置上一模拟回合可能误判的对战结束状态
    if g.outcome is not None and all(g.battle.teams[si].front.hp > 0 for si in (0, 1)):
        g.outcome = None
    return True


def _sync_prior_rival_pp(g, previous, opening, indices):
    """只读本视角上一轮明确给出的对侧 PP。按原始队伍槽和开局技能序核验。"""
    lineup = opening.get('teams', {}).get('rival', {}).get('pets', [])
    by_slot = {pet.get('slot'): pet for pet in lineup}
    for block in previous.get('blocks', []):
        for imp in block.get('impacts', []):
            if imp.get('side') != 'rival' or not imp.get('pp'):
                continue
            slot = imp.get('slot')
            index = indices[1].get(slot)
            pet = by_slot.get(slot)
            if index is None or not pet:
                continue
            skills = pet.get('skills') or []
            values = imp['pp']
            if len(values) != len(skills) or not all(type(v) is int and v >= 0 for v in values):
                continue
            order = [alias(s['id']) for s in skills if s.get('id')]
            if len(order) != len(values) or order != [s.sid for s in g.spec[1][index].skills]:
                continue
            g.pp[1][index][:] = values


def _expire_skipped_yanxia(g, view, obs, n):
    """用同一前排连续道具、来源带出和当前防控快照共同确认燕侠已过期。"""
    for side, key, owner in ((0, 'clientOwn', 'self'), (1, 'clientRival', 'rival')):
        pet, mem = g.info(side)
        if pet.name != '革凡普王':
            continue
        vs = view[key]
        guards = vs.get('guards')
        if not vs.get('index') or guards is None or any(x.get('skillId') == 2228 for x in guards):
            continue
        local = mem.get('local', {})
        timer = local.get('durations', {}).get('yanxia')
        if not timer or pet.skills[timer[0]].sid != 2228:
            continue
        # 道具回合没有调用 step。缺帧、异槽或中途重新出招均不据此消除。
        observed = False
        for previous in range(n - 1, n - timer[1] - 1, -1):
            actions = [b for b in obs.get(previous, {}).get('blocks', [])
                       if b.get('kind') == 'action' and (b.get('actor') or {}).get('side') == owner]
            if (not actions or actions[0].get('skillType') != 3
                    or any(b['actor'].get('slot') != vs['index'] or b.get('skillType') == 2
                           or (b.get('skillType') == 1 and b.get('skillId') == 2228)
                           for b in actions)):
                break
            observed |= any(b.get('skillType') == 5 and b.get('skillId') == 2228 for b in actions)
        else:
            if observed:
                plugin = pet_reg.get_plugin(pet.name)
                plugin._cancel_from_slot(local, 'yanxia', timer[0])
                plugin._cancel_from_slot(local, 'immune', timer[0])


def _sync_skipped_sources(g, blocks, indices):
    """只补确有来源格的前态；跳过回合不推进模拟时钟，不把录像末值写回。"""
    seen, advanced = set(), set()
    for b in blocks:
        # 缺指令/道具回合没有 g.step。下一次换入前必须保存离场者最后的实测精力，
        # 否则阵亡的邻位仍会被当作潘多拉可以消耗的存活队友。PP 帧的零值无效。
        for imp in b.get('impacts', []):
            if not imp.get('hpObserved') or imp.get('side') not in ('self', 'rival'):
                continue
            side = int(imp['side'] == 'rival')
            team = g.battle.teams[side]
            if indices[side].get(imp.get('slot')) == team.active and imp.get('hpLeft') is not None:
                team.front.hp = max(0, min(team.front.maximum, int(imp['hpLeft'])))
        actor = b.get('actor') or {}
        if b.get('kind') != 'action' or actor.get('side') not in ('self', 'rival'):
            continue
        i = int(actor['side'] == 'rival')
        if indices[i].get(actor.get('slot')) != g.battle.teams[i].active:
            continue
        pet, mem = g.info(i)
        local = mem['local']
        sid, typ = b.get('skillId'), b.get('skillType')
        k = next((k for k, skill in enumerate(pet.skills) if skill.sid == sid), None)
        first = i not in seen
        if typ in (1, 3):
            seen.add(i)
        if k is None:
            continue
        if typ == 1 and first and sid == 2570 and pet.name == '凌羽圣翼王' and not b.get('miss'):
            # 行空驭气的防控与最近主动槽，天气由下一帧正常同步。
            from pets.wing_king import WingKingPlugin
            WingKingPlugin.start_xingkong(local, k, g.turn)
            local['last'] = k
        if typ == 5 and sid == 3915 and pet.name == '艾克斯菲特':
            # 无动画来源帧仅推进已经存在的计时器，不触发任何有动画的回复/强化。
            if i in advanced:
                continue
            advanced.add(i)
            # g.turn 是上一个已结算的回合。仅折算到本地时钟，不提前推进整局。
            from phases import tick_durations
            timers = local.get('durations', {})
            keys = ('siwei_jump', 'immune', 'siwei_cap_150')
            shadow = {'durations': {key: list(timers[key]) for key in keys if key in timers}}
            expired = tick_durations(shadow, k, g.turn + 1)
            for key in keys:
                if key in expired:
                    del timers[key]
                    local.pop(key, None)
                elif key in shadow:
                    left = shadow['durations'][key][1]
                    timers[key] = [k, left, g.turn]
                    local[key] = g.turn + left
            if 'siwei_jump' in expired and local.get('siwei_final_done'):
                pet_reg.get_plugin(pet.name).on_duration_expire(
                    g, i, pet, mem, 'siwei_jump', k, None)


def _record_bench_from_blocks(g, blocks, bench_state, skipped_turn=False, indices=None, pending=None):
    """从官方结算块记录 teamHp 与潘多拉触发的队友厄影(speed -1)状态；跳过回合严格遵守 B34，仅在观测到 3913 魔攻+1 时补记魔能。"""
    if skipped_turn and indices is not None:
        _sync_skipped_sources(g, blocks, indices)
    acted = set()
    for b in blocks:
        b_sid = b.get('skillId')
        b_actor_side = (b.get('actor') or {}).get('side')
        is_pandora_act = b.get('kind') == 'action' and b_sid in (3910, 3911, 3912, 3913, 3914)
        # 跳过道具/缺指令回合仍有真实动作。只承认执行帧，不能把 type 5 占位当成续段。
        if (skipped_turn or pending is not None) and b.get('kind') == 'action' and b.get('skillType') == 1 and b_actor_side in ('self', 'rival'):
            si = int(b_actor_side == 'rival')
            team = g.battle.teams[si]
            slot = b['actor'].get('slot')
            active = team.active
            if b_sid == 3913 and (indices is None or indices[si].get(slot) == active):
                from phases import restart_follow
                pet = g.spec[si][active]
                k = next((j for j, sk in enumerate(pet.skills) if sk.sid == b_sid), None)
                if k is not None and pet.name == '厄影潘多拉':
                    local = g.memory[si][active].setdefault('local', {})
                    if (si, slot) in acted:
                        # 本轮 PP 对比结束后才同步已观测的续段。模拟已扣次则不重复扣。
                        left = local.get('follow', []).count(k)
                        if left and (skipped_turn or left == pending.get((si, active), ()).count(k)):
                            from timing import settle_combo
                            settle_combo(local, k, 0, 0, True, True)
                    elif skipped_turn:
                        drain = any(team.members[x].hp > 1 for x in team.bench() if abs(active-x) == 1)
                        restart_follow(local, k, 1 if drain else 2)
            acted.add((si, slot))
        # 跳过回合中潘多拉主动 3913 触发条款(3)（观测到自身 magic +1）→ 补记 1 层魔能（严守 B34：场下替死不加魔能）
        if skipped_turn and b.get('kind') == 'action' and b_sid == 3913 and b.get('skillType') == 1 and b_actor_side in ('self', 'rival'):
            si_p = 0 if b_actor_side == 'self' else 1
            if any(
                imp.get('side') == b_actor_side and (imp.get('props') or {}).get('magic', 0) > 0
                for imp in b.get('impacts', [])
            ):
                act_idx = g.battle.teams[si_p].active
                if g.spec[si_p][act_idx].name == '厄影潘多拉' and g.battle.teams[si_p].members[act_idx].hp > 0:
                    g.charge(g.memory[si_p][act_idx])
        # 跳过回合中使用道具(skillType=3)的一方清空 last，防止下回合 3912 等“删除最近使用技能PP”误删旧招
        if skipped_turn and b.get('kind') == 'action' and b.get('skillType') == 3 and b_actor_side in ('self', 'rival'):
            si_i = 0 if b_actor_side == 'self' else 1
            g.info(si_i)[1].get('local', {}).pop('last', None)
        # 跳过回合中混沌石王使用 1842 孤壑分疆时，补记碎岩标记与非石系额外耗 1PP 压力
        if skipped_turn and b.get('kind') == 'action' and b_sid == 1842 and b_actor_side in ('self', 'rival'):
            si_c = 0 if b_actor_side == 'self' else 1
            si_t = 1 - si_c
            tgt_slot = g.battle.teams[si_t].active
            if g.battle.teams[si_t].members[tgt_slot].hp > 0:
                tloc = g.info(si_t)[1].setdefault('local', {})
                tloc['suiyan_mark'] = True
                plist = tloc.setdefault('pressure', [])
                if (2, '石') not in plist:
                    plist.append((2, '石'))
                cloc = g.info(si_c)[1].setdefault('local', {})
                cloc['suiyan_clear'] = g.turn + 3
                cloc['suiyan_target'] = [si_t, tgt_slot]
        for imp in b.get('impacts', []):
            if is_pandora_act and imp.get('side') == b_actor_side:
                pr = imp.get('props') or {}
                imp_slot = imp.get('slot')
                if pr.get('speed', 0) < 0 and isinstance(imp_slot, int) and imp_slot >= 1:
                    si_p = 0 if b_actor_side == 'self' else 1
                    b_idx = imp_slot - 1 if indices is None else indices[si_p].get(imp_slot)
                    if b_idx is not None and b_idx < len(g.battle.teams[si_p].members):
                        prev_bs = bench_state.get((si_p, b_idx), {})
                        bench_state[(si_p, b_idx)] = {
                            'hp': prev_bs.get('hp', g.battle.teams[si_p].members[b_idx].hp),
                            'shadow': True,
                            'dead': bool(prev_bs.get('dead')),
                            'speed_neg': True,
                        }
                        g.memory[si_p][b_idx]['shadow'] = True
                        if b_idx != g.battle.teams[si_p].active:
                            g.battle.teams[si_p].members[b_idx].stages['速度'] = min(-1, g.battle.teams[si_p].members[b_idx].stages.get('速度', 0))
            thp = imp.get('teamHp')
            if not thp:
                continue
            si_t = 0 if imp.get('side') == 'self' else 1
            team_t = g.battle.teams[si_t]
            for idx_t, val_t in enumerate(thp):
                if indices is not None:
                    idx_t = indices[si_t].get(idx_t + 1)
                if idx_t is None or idx_t >= len(team_t.members):
                    continue
                hp_t = int(val_t)
                prev_bs = bench_state.get((si_t, idx_t), {})
                was_dead = bool(prev_bs.get('dead'))
                sh_t = bool(prev_bs.get('shadow') or g.memory[si_t][idx_t].get('shadow'))
                # 仅在非当前在场或明确 hp<=0 时记录阵亡，避免误锁合法主动技能
                is_dead = (hp_t <= 0 and idx_t != team_t.active) or (was_dead and hp_t <= 0)
                bench_state[(si_t, idx_t)] = {
                    'hp': hp_t,
                    'shadow': sh_t,
                    'dead': is_dead,
                    'speed_neg': bool(prev_bs.get('speed_neg')),
                }


def _official_slots(opening, ctxs, pid_to_slot, slot_to_idx=None):
    """录像为一基队伍槽，模拟器按实际出场顺序压缩，必须经身份转换。"""
    slots = {0: {}, 1: {}}
    for si, side in enumerate(('self', 'rival')):
        pets = opening.get('teams', {}).get(side, {}).get('pets', [])
        observed = [(p.get('slot'), p.get('id')) for p in pets]
        for _, view, _, _ in ctxs:
            pet = (view or {}).get(('clientOwn', 'clientRival')[si]) or {}
            observed.append((pet.get('index'), pet.get('id')))
        for slot, pid in observed:
            if slot and pid:
                row = slots[si]
                row[slot] = pid if row.get(slot, pid) == pid else None
    indices = {
        si: {
            n: (slot_to_idx[si].get(n) if slot_to_idx is not None and n in slot_to_idx[si] else pid_to_slot[si].get(p))
            for n, p in row.items()
        }
        for si, row in slots.items()
    }
    return slots, indices


def _extract_cmds(g, ev, view, pid_to_slot, slots=None, next_view=None, issues=None, switches=None, slot_to_idx=None):
    """只读首次行动。明示槽位优先，缺槽时才由次回合换入身份补全。"""
    issues = [] if issues is None else issues
    cmds = {}
    for b in ev.get('blocks', []):
        if b.get('kind') != 'action':
            continue
        si = 0 if b['actor']['side'] == 'self' else 1
        if si in cmds:
            continue
        st = b.get('skillType')
        cmds[si] = None
        raw = b.get('skillId')
        if st == 1:
            sid = alias(raw)
            pet = g.info(si)[0]
            idx = next((i for i, s in enumerate(pet.skills) if s.sid == sid), None)
            if idx is None:
                issues.append(('技能未映射', f'{pet.name}/{raw}'))
            else:
                cmds[si] = f'm{idx}'
        elif st == 2:
            key = ('clientOwn', 'clientRival')[si]
            nxt = (next_view or {}).get(key) or {}
            row = (slots or {}).get(si, {})
            slot = raw or b['actor'].get('slot')
            pid = row.get(slot)
            source = '动作槽位'
            if slot not in row and (not slot or nxt.get('index') == slot):
                pid = nxt.get('id')
                source = '下一回合前排'
            idx = (
                slot_to_idx[si].get(slot)
                if slot_to_idx is not None and slot in slot_to_idx[si]
                else pid_to_slot[si].get(pid)
            )
            if idx is not None and idx in g.battle.teams[si].bench() and g.spec[si][idx].pid == pid:
                cmds[si] = f's{idx}'
            else:
                issues.append(('换宠目标未解析' if idx is None else '换宠目标不可用', f'{si}/{slot}/{pid}'))
            if switches is not None:
                switches.append(dict(方=si,录像槽=slot,目标=pid,来源=source,指令=cmds[si],
                                     指令目标=g.spec[si][idx].pid if cmds[si] else None,
                                     下轮前排=nxt.get('id'),下轮槽=nxt.get('index')))
        else:
            issues.append(({3:'道具', 4:'退出帧'}.get(st, '非技能指令'), f'{si}/{st}/{raw}'))
    if len(cmds) < 2:
        issues.append(('缺一方主动指令', str(sorted(set((0, 1)) - set(cmds)))))
    return cmds.get(0), cmds.get(1)


def _field_name(g):
    if any(s.kind == '锁定' for s in g.board.sides):
        return '锁定'
    return g.common_field() or ''



def _sync_own_pp(g, own_view, pid_to_slot, slot_to_idx=None):
    """回合开始同步己方前排 4 格技能的实际 PP（clientOwn.skills），返回 {sid: pp} 快照。"""
    skills_obs = own_view.get('skills') or []
    if not skills_obs:
        return {}
    slot = _resolve_sim_slot(0, own_view, pid_to_slot, slot_to_idx)
    if slot is None:
        return {}
    obs_map = {}
    for item in skills_obs:
        if isinstance(item, dict) and item.get('id') is not None and item.get('pp') is not None:
            obs_map[alias(int(item['id']))] = max(0, int(item['pp']))
    if not obs_map:
        return {}
    spec_skills = g.spec[0][slot].skills
    synced = {}
    for idx, sk in enumerate(spec_skills):
        if sk.sid in obs_map:
            g.pp[0][slot][idx] = obs_map[sk.sid]
            synced[sk.sid] = obs_map[sk.sid]
    return synced


def _check_own_pp_diff(g, j, n, own_v, nxt_view, pid_to_slot, pre_own_pp, pets_cat, skills_cat, switched, used_item, slot_to_idx=None):
    """回合结束后逐技能比对己方前排引擎 PP 与官方下回合开场 clientOwn.skills PP。"""
    if not nxt_view or switched or used_item or not pre_own_pp:
        return []
    nown = nxt_view.get('clientOwn') or {}
    if nown.get('id') != own_v.get('id') or int(nown.get('hp', 0)) <= 0:
        return []
    if own_v.get('index') is not None and nown.get('index') is not None and own_v.get('index') != nown.get('index'):
        return []
    next_obs = nown.get('skills') or []
    if not next_obs:
        return []
    slot = _resolve_sim_slot(0, own_v, pid_to_slot, slot_to_idx)
    if slot is None:
        return []
    off_map = {}
    for item in next_obs:
        if isinstance(item, dict) and item.get('id') is not None and item.get('pp') is not None:
            off_map[alias(int(item['id']))] = max(0, int(item['pp']))
    out = []
    pname = pets_cat[own_v['id']]['pet']
    for idx, sk in enumerate(g.spec[0][slot].skills):
        if sk.sid not in off_map or sk.sid not in pre_own_pp:
            continue
        off_pp = off_map[sk.sid]
        sim_pp = int(g.pp[0][slot][idx])
        if off_pp != sim_pp:
            sname = skills_cat.get((own_v['id'], sk.sid), {}).get('skill', sk.name or str(sk.sid))
            out.append({
                '局': j, '回合': n, '严重度': 'MED', '类别': 'PP_DIFF',
                '宠物': pname, '技能': sname,
                '官方结果': str(off_pp), '引擎结果': str(sim_pp),
                '说明': f'己方前排技能({sk.sid}) PP 不一致（回合前={pre_own_pp[sk.sid]}）',
            })
    return out


def audit_match(j, d, raw_txt, pets_cat, skills_cat, skip_reasons=None, talent_stats=None, panel_stats=None, unexecuted=None, switches=None, *, rival_panels=None, battle_bonuses=False):
    pets_cat, skills_cat = _augment_cats_with_p13(pets_cat, skills_cat)
    m = q.p.inspect(d, raw_txt)
    obs = {e['round']: e for e in q.p.raw.settlements(m)}
    ctxs = list(q.contexts(d, m))
    slot_to_idx = {0: {}, 1: {}}
    teams, pid_to_slot = _build_match_rosters(ctxs, obs, pets_cat, skip_reasons=skip_reasons, talent_stats=talent_stats, panel_stats=panel_stats, opening=m.get("opening"), rival_panels=rival_panels, battle_bonuses=battle_bonuses, slot_to_idx_out=slot_to_idx)
    def skip(n, reason, detail=''):
        if unexecuted is not None:
            unexecuted.append(dict(局=j, 回合=n, 原因=reason, 详情=detail))
    slots, indices = _official_slots(m.get('opening') or {}, ctxs, pid_to_slot, slot_to_idx=slot_to_idx)
    if not teams[0] or not teams[1]:
        for n in obs:
            skip(n, '队伍未加载')
        return 0, []

    g = ladder.LadderGame([teams[0], teams[1]], seed=42)
    audited = 0
    diffs = []
    ctx_by_round = {n: view for n, view, _, _ in ctxs if view}
    last_pp_obs = {}  # (si, pid) -> list[int]
    bench_state = {}  # (si, slot) -> {'hp', 'shadow', 'dead'}

    for n, ev in sorted(obs.items()):
        view = ctx_by_round.get(n)
        if not view:
            skip(n, '无前态')
            continue
        previous = obs.get(n - 1, {})
        _sync_prior_rival_pp(g, previous, m.get('opening') or {}, indices)
        view = _after_items(view, previous)
        if not _sync_round_state(g, view, pid_to_slot, round_no=n, bench_state=bench_state, slot_to_idx=slot_to_idx):
            skip(n, '前排未加载')
            continue
        issues, moves = [], []
        c0, c1 = _extract_cmds(g, ev, view, pid_to_slot, slots, ctx_by_round.get(n+1), issues, moves, slot_to_idx=slot_to_idx)
        for move in moves:
            move.update(局=j, 回合=n, 已执行=False)
            if switches is not None:
                switches.append(move)
        if not c0 or not c1:
            skip(n, issues[0][0], ' / '.join(f'{a} {b}' for a,b in issues))
            _record_bench_from_blocks(g, ev.get('blocks', []), bench_state, skipped_turn=True, indices=indices)
            continue
        _expire_skipped_yanxia(g, view, obs, n)
        own_v, riv_v = view['clientOwn'], view['clientRival']
        pre_own_pp = _sync_own_pp(g, own_v, pid_to_slot, slot_to_idx=slot_to_idx)
        for si, cmd in ((0, c0), (1, c1)):
            if cmd.startswith('m'):
                k = int(cmd[1:])
                slot = g.battle.teams[si].active
                if g.pp[si][slot][k] <= 0:
                    g.pp[si][slot][k] = 1
            # 若上一模拟回合因未复刻官方 miss 产生残留 induce，导致官方实际执行的合法指令被拦截，则清除该残留状态
            local = g.info(si)[1].get('local', {})
            lock = local.get('induce')
            if lock and cmd != f'm{lock[0]}' and cmd not in g.legal(si):
                local.pop('induce', None)
                local.pop('induce_detached', None)
                local.pop('induce_source', None)
            # 若上一模拟回合因分支差异残留 follow/cannot_act_turn/控制状态，导致官方实际执行的主动指令被 g.legal 拦截，则清除残留
            if cmd != 'wait' and cmd not in g.legal(si) and 'wait' in g.legal(si):
                local.pop('follow', None)
                if local.get('cannot_act_turn') == g.turn:
                    local.pop('cannot_act_turn', None)
                front = g.battle.teams[si].front
                for _ctrl in ('迷惑', '冰冻', '睡眠', '恐惧', '麻醉', '石化'):
                    front.ticks.pop(_ctrl, None)

        pre_pp = {
            0: last_pp_obs.get((0, own_v['id'])),
            1: last_pp_obs.get((1, riv_v['id'])),
        }
        pre_hp = {0: int(own_v['hp']), 1: int(riv_v['hp'])}
        pre_max = {0: int(own_v['maxHp']), 1: int(riv_v['maxHp'])}

        try:
            pending = {(i, t.active): tuple(g.info(i)[1]['local'].get('follow', ()))
                       for i, t in enumerate(g.battle.teams)}
            g.step(c0, c1)
            for move in moves:
                move['已执行'] = True
                si = move['方']
                move['结算前排'] = g.spec[si][g.battle.teams[si].active].pid
        except Exception as exc:
            skip(n, 'ENGINE_ERR', repr(exc))
            diffs.append({
                '局': j, '回合': n, '严重度': 'HIGH', '类别': 'ENGINE_ERR',
                '宠物': pets_cat[own_v['id']]['pet'], '技能': f'{c0}/{c1}',
                '官方结果': '正常结算', '引擎结果': repr(exc), '说明': '引擎执行回合抛异常',
            })
            continue

        audited += 1
        blocks = ev.get('blocks', [])
        first_acts = {}
        switched = False
        used_item = False
        has_miss = False
        for b in blocks:
            if b.get('kind') != 'action':
                continue
            st = b.get('skillType')
            if st == 2:
                switched = True
            elif st in (3, 4):
                used_item = True
            elif st == 1:
                si = 0 if b['actor']['side'] == 'self' else 1
                if si not in first_acts:
                    first_acts[si] = b
                if b.get('miss'):
                    has_miss = True

        # 更新最新观测 PP
        round_pp_after = {}
        for b in blocks:
            for imp in b.get('impacts', []):
                if imp.get('pp'):
                    si = 0 if imp['side'] == 'self' else 1
                    vs = own_v if si == 0 else riv_v
                    last_pp_obs[(si, vs['id'])] = list(imp['pp'])
                    round_pp_after[si] = list(imp['pp'])

        # 1. FIELD_DIFF：对比下回合官方 clientField 与本地引擎场地
        nxt_view = ctx_by_round.get(n + 1)
        if nxt_view:
            ncf = nxt_view.get('clientField') or {}
            off_field = ''
            if ncf.get('visible') and int(ncf.get('weatherLeft') or 0) >= 2:
                off_field = _WEATHER_ID_TO_FIELD.get(ncf.get('weatherId'), '')
            sim_field = _field_name(g)
            if off_field != sim_field and (off_field or sim_field):
                b0 = first_acts.get(0) or {}
                diffs.append({
                    '局': j, '回合': n, '严重度': 'HIGH', '类别': 'FIELD_DIFF',
                    '宠物': pets_cat[own_v['id']]['pet'],
                    '技能': skills_cat.get((own_v['id'], b0.get('skillId')), {}).get('skill', str(b0.get('skillId', ''))),
                    '官方结果': off_field or '无', '引擎结果': sim_field or '无',
                    '说明': '回合末场地状态不一致',
                })

        # 2. STAGE_DIFF：未换宠、未阵亡、无 miss 时对比下回合开场强化
        if nxt_view and not switched and not has_miss:
            for si, skey in ((0, 'clientOwn'), (1, 'clientRival')):
                nvs = nxt_view.get(skey) or {}
                ovs = own_v if si == 0 else riv_v
                if nvs.get('id') != ovs.get('id') or int(nvs.get('hp', 0)) <= 0:
                    continue
                off_stg = [int(x) for x in (nvs.get('stages') or [0] * 7)[:7]]
                sim_front = g.battle.teams[si].front
                sim_stg = [int(sim_front.stages.get(st, 0)) for st in _STAGE_NAMES]
                if off_stg != sim_stg:
                    act = first_acts.get(si) or {}
                    pname = pets_cat[ovs['id']]['pet']
                    sname = skills_cat.get((ovs['id'], act.get('skillId')), {}).get('skill', str(act.get('skillId', '')))
                    diffs.append({
                        '局': j, '回合': n, '严重度': 'MED', '类别': 'STAGE_DIFF',
                        '宠物': pname, '技能': sname,
                        '官方结果': str(off_stg), '引擎结果': str(sim_stg),
                        '说明': '回合末强化等级不一致',
                    })

        # 3. PP_DIFF：己方前排逐技能 PP 变动比对（排除吃药/换宠/跳过回合）
        if c0 != 'wait' and c1 != 'wait':
            diffs.extend(_check_own_pp_diff(
                g, j, n, own_v, nxt_view, pid_to_slot, pre_own_pp,
                pets_cat, skills_cat, switched, used_item, slot_to_idx=slot_to_idx,
            ))

        _record_bench_from_blocks(g, blocks, bench_state, indices=indices, pending=pending)

        # 记录官方已确认的阵亡状态到 bench_state，避免场下已死队友在后续回合复活干扰厄影/相邻判定
        if nxt_view:
            for si, skey in ((0, 'clientOwn'), (1, 'clientRival')):
                nvs = nxt_view.get(skey) or {}
                ovs = own_v if si == 0 else riv_v
                slot_o = pid_to_slot[si].get(ovs['id'])
                if slot_o is None:
                    continue
                if nvs.get('id') == ovs['id'] and int(nvs.get('hp', 1)) <= 0:
                    bench_state[(si, slot_o)] = {
                        'hp': 0,
                        'shadow': bool(g.memory[si][slot_o].get('shadow')),
                        'dead': True,
                    }
                elif nvs.get('id') != ovs['id']:
                    # 若发生换宠且官方结算块中记录了该宠物 hp 归零，则标记 dead
                    o_side_str = 'self' if si == 0 else 'rival'
                    cur_hp = int(ovs.get('hp', 1))
                    for b in blocks:
                        for imp in b.get('impacts', []):
                            if imp.get('side') == o_side_str and isinstance(imp.get('hp'), int):
                                cur_hp = imp['hp']
                    if cur_hp <= 0:
                        bench_state[(si, slot_o)] = {
                            'hp': 0,
                            'shadow': bool(g.memory[si][slot_o].get('shadow')),
                            'dead': True,
                        }

        # 4. HEAL_DIFF & FIXED_DMG_DIFF：针对变化技能（非 miss、非满血溢出）
        for si, act in first_acts.items():
            if act.get('miss'):
                continue
            vs = own_v if si == 0 else riv_v
            smeta = skills_cat.get((vs['id'], act.get('skillId')), {})
            if not smeta or not smeta.get('kind', '').endswith('变化'):
                continue
            off_heal = sum(
                imp['hpDelta'] for imp in act.get('impacts', [])
                if imp.get('side') == act['actor']['side'] and imp.get('hpDelta', 0) > 0
            )
            foe_dealt = sum(
                -imp['hpDelta'] for b2 in blocks if b2.get('kind') == 'action'
                for imp in b2.get('impacts', [])
                if imp.get('side') == act['actor']['side'] and imp.get('hpDelta', 0) < 0
            )
            if foe_dealt == 0 and off_heal > 0 and pre_hp[si] + off_heal < pre_max[si]:
                # 仅记录明显异常：如本地引擎完全未回血
                if g.battle.teams[si].front.hp <= pre_hp[si] and off_heal >= 10:
                    diffs.append({
                        '局': j, '回合': n, '严重度': 'MED', '类别': 'HEAL_DIFF',
                        '宠物': pets_cat[vs['id']]['pet'], '技能': smeta.get('skill', ''),
                        '官方结果': f'+{off_heal}', '引擎结果': f'{g.battle.teams[si].front.hp - pre_hp[si]:+d}',
                        '说明': '变化技回血缺失或差异较大',
                    })

    return audited, diffs


def _perspective_key(m, reverse=False):
    """只用双方站位和逐动签名确认对局，禁止用结算值填充模拟状态。"""
    teams = (m.get('opening') or {}).get('teams', {})
    sides = ('rival', 'self') if reverse else ('self', 'rival')
    lineup = []
    for side in sides:
        pets = teams.get(side, {}).get('pets', [])
        roster = [(p.get('slot'), p.get('id'), p.get('maxHp')) for p in pets]
        if not roster or not all(all(x) for x in roster) or len({x[0] for x in roster}) != len(roster):
            return None
        lineup.append(tuple(sorted(roster)))
    actions = []
    for ev in q.p.raw.settlements(m):
        for b in ev.get('blocks', []):
            if b.get('kind') != 'action':
                continue
            actor = b.get('actor') or {}
            if actor.get('side') not in sides:
                return None
            impacts = tuple((i.get('hpDelta'), i.get('hpLeft')) for i in b.get('impacts', []) if i.get('hpObserved'))
            actions.append((ev['round'], sides.index(actor['side']), actor.get('slot'),
                            b.get('skillType'), b.get('skillId'), impacts))
    return (tuple(lineup), tuple(actions)) if actions else None


def _paired_panels(matches):
    # 同包、双向唯一匹配。只读取对侧自己的开局六维，不导入其回合中任何数值。
    from collections import defaultdict
    by_key = defaultdict(list)
    for k, match in matches.items():
        key = _perspective_key(match)
        if key:
            by_key[key].append(k)
    result = {}
    for k, match in matches.items():
        candidates = by_key.get(_perspective_key(match, True), [])
        if len(candidates) != 1 or candidates[0] == k or len(by_key.get(_perspective_key(match), [])) != 1:
            continue
        pets = matches[candidates[0]]['opening']['teams']['self']['pets']
        # 允许同种多只。镜像匹配仍要求站位、最大精力、逐动签名双向唯一。
        counts = Counter(p['id'] for p in pets)
        result[k] = {
            ((p['slot'], p['id']) if counts[p['id']] > 1 else p['id']): p['panel']
            for p in pets if (p.get('panel') or {}).get('panelSpeed')
        }
    return result


def run(path: Path, *, paired_panels=False, battle_bonuses=False):
    docs, raw, skipped, td = _load_archive(path)
    try:
        pets_cat = q.p.source.catalog()[0]
        skills_cat = q.catalog()

        total_rounds = 0
        total_audited = 0
        all_diffs = []
        unexecuted, switches, missing = [], [], []
        skip_reasons = Counter()
        talent_stats = Counter()
        panel_stats = Counter()
        matches = {k: q.p.inspect(d, raw[k]) for k, d in docs.items() if k in raw} if paired_panels else {}
        paired = _paired_panels(matches)
        for j, (k, d) in enumerate(docs.items(), 1):
            if k not in raw:
                missing.append(j)
                continue
            m = q.p.inspect(d, raw[k])
            total_rounds += len(q.p.raw.settlements(m))
            audited, diffs = audit_match(j, d, raw[k], pets_cat, skills_cat, skip_reasons, talent_stats, panel_stats, unexecuted, switches, rival_panels=paired.get(k), battle_bonuses=battle_bonuses)
            total_audited += audited
            all_diffs.extend(diffs)
    finally:
        if td is not None:
            td.cleanup()

    by_cat = dict(Counter(r['类别'] for r in all_diffs))
    grouped = defaultdict(list)
    for r in all_diffs:
        grouped[(r['类别'], r['宠物'], r['技能'])].append(f"M{r['局']}R{r['回合']}")
    grouped_top = [
        {'类别': k[0], '宠物': k[1], '技能': k[2], '次数': len(v), '样本': v[:6]}
        for k, v in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]
    if total_rounds != total_audited + len(unexecuted):
        raise ValueError('录像结算轮与执行、未执行轮数不守恒')
    summary = {
        '缺原录像局号': missing,
        '未执行回合数': len(unexecuted),
        '未执行原因统计': dict(Counter(r['原因'] for r in unexecuted)),
        '未执行回合明细': unexecuted,
        '换宠目标错误数': sum(r['指令目标'] != r['目标'] for r in switches if r['已执行']),
        '换宠明细': switches,
        '局数': len(docs),
        '跳过残局数': skipped,
        '总回合': total_rounds,
        '成功审计回合数': total_audited,
        '差异总数': len(all_diffs),
        '分类统计': by_cat,
        '跳过物种数': sum(skip_reasons.values()),
        '跳过原因明细': dict(skip_reasons),
        '血脉推断统计': dict(talent_stats),
        '面板速度统计': dict(panel_stats),
        '应用装备与守护兽四维加成': battle_bonuses,
    }
    return summary, all_diffs, grouped_top


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--top', type=int, default=20)
    parser.add_argument('-o', type=Path)
    parser.add_argument('--battle-bonuses', action='store_true', help='叠加录像已知的装备与守护兽双攻双防，不推断未知培养值')
    parser.add_argument('--paired-panels', action='store_true', help='使用同包反向唯一匹配录像的开局己方面板')
    args = parser.parse_args()

    summary, diffs, grouped_top = run(args.archive, paired_panels=args.paired_panels, battle_bonuses=args.battle_bonuses)
    print('SUMMARY:', json.dumps(summary, ensure_ascii=False))
    print(f'=== TOP {min(args.top, len(grouped_top))} SUSPECTS ===')
    for row in grouped_top[:args.top]:
        print(' ', row)
    if args.o:
        args.o.write_text(
            json.dumps({'summary': summary, 'grouped_top': grouped_top, 'diffs': diffs}, ensure_ascii=False, indent=2),
            encoding='utf-8',
        )


if __name__ == '__main__':
    main()
