"""Batch 99a 专项单测：b99 机制观测契约、UniversalBattleACV4 零初始化残差、
L/C/N 兼容对照、两步梯度冒烟、32+ 对反事实、256+ 组零泄露与速度收紧校验。
"""
import copy
from dataclasses import replace
from pathlib import Path
import random
import sys
import tempfile
import unittest

import numpy as np
import torch
import torch.nn.functional as F

D2_DIR = Path(__file__).resolve().parent
if str(D2_DIR) not in sys.path:
    sys.path.insert(0, str(D2_DIR))

from ai_v2.team_pool import TeamPool
from ai_v3 import eval_search_v3
from ai_v3 import mechanisms99 as m99
from ai_v3 import model_v3 as mdl
from ai_v3 import obs_v3 as obs
from ai_v3 import search_v3 as s3
from ai_v3 import tactics95 as t95
from ai_v3.env_v3 import LadderBattleEnvV3
import pets


def _assert_mask_contract(tc: unittest.TestCase, pub: dict):
    """校验 9 个 b99 字段 shape、dtype 及 (applicable, known) 严禁 (0, 1)、(1, 0) 强制 0.0。"""
    specs = (
        ('unit_mechanisms', (12, 24)),
        ('target_relations', (2, 6, 8)),
        ('action_conditions', (4, 16)),
    )
    for base, shape in specs:
        v = np.asarray(pub[base], dtype=np.float32)
        k = np.asarray(pub[base + '_known'], dtype=np.bool_)
        a = np.asarray(pub[base + '_applicable'], dtype=np.bool_)
        tc.assertEqual(v.shape, shape, base)
        tc.assertEqual(k.shape, shape, base + '_known')
        tc.assertEqual(a.shape, shape, base + '_applicable')
        tc.assertTrue(np.isfinite(v).all(), base)
        # 严禁 (applicable=0, known=1)
        tc.assertFalse(bool((~a & k).any()), f'非法 mask (0,1) in {base}')
        # (applicable=1, known=0) 必须强制写 0.0
        unknown_vals = v[a & ~k]
        if unknown_vals.size > 0:
            tc.assertTrue(bool((unknown_vals == 0.0).all()), f'(1,0) 非零 in {base}')
        # (applicable=0, known=0) 必须写 0.0
        na_vals = v[~a]
        if na_vals.size > 0:
            tc.assertTrue(bool((na_vals == 0.0).all()), f'(0,0) 非零 in {base}')


def _make_env(pool, own, foe, side: int, seed: int, obs_version: str = 'b99'):
    env = LadderBattleEnvV3(mode='meta_teams', team_pool=pool, use_pbrs=False, max_turns=100, obs_version=obs_version, seed=seed)
    left, right = (foe, own) if side else (own, foe)
    env.reset(seed=seed, team0=left, team1=right)
    return env


class Batch99aTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.threads = torch.get_num_threads()
        torch.set_num_threads(1)
        cls.pool, cls.teams = t95.pool_and_teams()
        cls.run_g_v32 = mdl.load_actor_bundle_v3(str(t95.RUN_G), device='cpu')
        cls.run_g_v4 = mdl.load_actor_bundle_v3(str(t95.RUN_G), device='cpu', target_arch='v4')

    @classmethod
    def tearDownClass(cls):
        torch.set_num_threads(cls.threads)

    def test_b99_tensor_contract_and_b95_exact_base_fields(self):
        env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), 0, t95.SEEDS[0])
        b95 = obs.extract_public_obs_v3(env.game, 0, env.tracker, version='b95')
        b99 = obs.extract_public_obs_v3(env.game, 0, env.tracker, version='b99')
        self.assertEqual(len(b95), 20)
        self.assertEqual(len(b99), 29)
        for k in b95:
            self.assertEqual(b99[k], b95[k], f'基础字段 {k} 在 b99 与 b95 间不一致')
        for k in m99.B99_OBS_KEYS:
            self.assertIn(k, b99)
        _assert_mask_contract(self, b99)

        # 验证 collate dtype 与形状
        t_dict = mdl.collate_public_obs_v3([b99], device='cpu')
        for fk in m99.B99_FLOAT_KEYS:
            self.assertEqual(t_dict[fk].dtype, torch.float32)
        for bk in m99.B99_BOOL_KEYS:
            self.assertEqual(t_dict[bk].dtype, torch.bool)
        self.assertEqual(tuple(t_dict['unit_mechanisms'].shape), (1, 12, 24))
        self.assertEqual(tuple(t_dict['target_relations'].shape), (1, 2, 6, 8))
        self.assertEqual(tuple(t_dict['action_conditions'].shape), (1, 4, 16))
        # 验证 448 float + 896 bool
        total_f = sum(t_dict[k].numel() for k in m99.B99_FLOAT_KEYS)
        total_b = sum(t_dict[k].numel() for k in m99.B99_BOOL_KEYS)
        self.assertEqual(total_f, 448)
        self.assertEqual(total_b, 896)

        # 验证主/次资源槽静态固定不随层数互换
        g = env.game
        mem = g.memory[0][0]
        mem['melody'] = 0; mem['songs'] = 3
        p1 = obs.extract_public_obs_v3(g, 0, env.tracker, version='b99')['unit_mechanisms'][0]
        mem['melody'] = 5; mem['songs'] = 0
        p2 = obs.extract_public_obs_v3(g, 0, env.tracker, version='b99')['unit_mechanisms'][0]
        self.assertEqual(p1[0], p2[0])
        self.assertEqual(p1[6], p2[6])
        self.assertNotEqual(p1[0], p1[6])

    def test_all_178_pets_load_encode_and_coverage_stats(self):
        cov = m99.audit_178_pet_coverage()
        self.assertEqual(cov['total'], len(pets.REGISTRY))
        self.assertEqual(sum(cov['counts'].values()), cov['total'])
        self.assertGreaterEqual(cov['counts']['supported'], 50)

        names = sorted(pets.REGISTRY.keys())
        for start in range(0, len(names), 6):
            chunk = names[start : start + 6]
            while len(chunk) < 6:
                chunk.append(names[len(chunk) % len(names)])
            t0 = self.pool.compile_team([{'name': nm} for nm in chunk])
            t1 = self.pool.compile_team([{'name': nm} for nm in chunk])
            env = _make_env(self.pool, t0, t1, 0, 99000 + start, obs_version='b99')
            for s in (0, 1):
                pub = obs.extract_public_obs_v3(env.game, s, env.tracker, version='b99')
                _assert_mask_contract(self, pub)
                legal = env.legal_commands(s)
                self.assertTrue(len(legal) >= 1, f'空合法动作: {chunk}')

    def test_lcn_equivalence_gru_reload_and_whitelist(self):
        # 1) N (V4 + Run G 零残差 + b99) vs C (V32 + Run G + b95): 单步 & 双席
        o99_ref = None
        mk_ref = None
        lp_n_ref = None
        hn_ref = None
        for side in (0, 1):
            env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), side, t95.SEEDS[0])
            b95 = obs.extract_public_obs_v3(env.game, side, env.tracker, version='b95')
            b99 = obs.extract_public_obs_v3(env.game, side, env.tracker, version='b99')
            mk = torch.tensor([obs.legal_mask(env.legal_commands(side))], dtype=torch.bool)
            o95 = mdl.collate_public_obs_v3([b95])
            o99 = mdl.collate_public_obs_v3([b99])
            h0 = self.run_g_v32.init_hidden(1)
            with torch.no_grad():
                lp_c, hc = self.run_g_v32.forward_policy_logits(o95, h0, mk)
                lp_n, hn = self.run_g_v4.forward_policy_logits(o99, h0, mk)
                _, pc, _, _, hc2 = self.run_g_v32.act_with_opp_preds(o95, mk, h0, deterministic=True)
                _, pn, _, _, hn2 = self.run_g_v4.act_with_opp_preds(o99, mk, h0, deterministic=True)
            self.assertLessEqual(float((lp_c - lp_n).abs().max().item()), 1e-6)
            self.assertLessEqual(float((pc - pn).abs().max().item()), 1e-6)
            self.assertLessEqual(float((hc - hn).abs().max().item()), 1e-6)
            self.assertLessEqual(float((hc2 - hn2).abs().max().item()), 1e-6)
            o99_ref, mk_ref, lp_n_ref, hn_ref = o99, mk, lp_n, hn

        # 2) 整段多步 GRU 一致性
        env = _make_env(self.pool, self.teams[0], self.teams[5], 0, 99123, obs_version='b99')
        hc = self.run_g_v32.init_hidden(1)
        hn = self.run_g_v4.init_hidden(1)
        for _ in range(5):
            if env.done:
                break
            b95 = obs.extract_public_obs_v3(env.game, 0, env.tracker, version='b95')
            b99 = obs.extract_public_obs_v3(env.game, 0, env.tracker, version='b99')
            mk = torch.tensor([obs.legal_mask(env.legal_commands(0))], dtype=torch.bool)
            with torch.no_grad():
                _, pc, _, _, hc = self.run_g_v32.act_with_opp_preds(mdl.collate_public_obs_v3([b95]), mk, hc)
                _, pn, _, _, hn = self.run_g_v4.act_with_opp_preds(mdl.collate_public_obs_v3([b99]), mk, hn)
            self.assertLessEqual(float((pc - pn).abs().max().item()), 1e-6)
            self.assertLessEqual(float((hc - hn).abs().max().item()), 1e-6)
            l0, l1 = env.legal_commands(0), env.legal_commands(1)
            env.step(l0[0], l1[0])

        # 3) 保存与重载元数据 + strict key 白名单拦截
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'v4_bundle.pt'
            self.run_g_v4.export_actor_bundle(p, obs_version='b99', base_checkpoint_sha256='abc123')
            reloaded = mdl.load_actor_bundle_v3(p, device='cpu')
            self.assertEqual(reloaded.arch, 'v4')
            self.assertEqual(reloaded.obs_version, 'b99')
            self.assertEqual(reloaded.schema_hash, m99.B99_SCHEMA_HASH)
            self.assertEqual(reloaded.mechanism_vocab_hash, m99.MECHANISM_VOCAB_HASH)
            self.assertEqual(reloaded.base_checkpoint_sha256, 'abc123')
            with torch.no_grad():
                lp_r, hr = reloaded.forward_policy_logits(o99_ref, h0, mk_ref)
            self.assertLessEqual(float((lp_r - lp_n_ref).abs().max().item()), 1e-6)
            self.assertLessEqual(float((hr - hn_ref).abs().max().item()), 1e-6)

            # 注入非法 unexpected key -> 必须报 RuntimeError
            bad_p = Path(tmp) / 'bad.pt'
            blob = torch.load(p, map_location='cpu', weights_only=False)
            blob['actor_state_dict']['bogus_layer.weight'] = torch.zeros(1)
            torch.save(blob, bad_p)
            with self.assertRaises(RuntimeError):
                mdl.load_actor_bundle_v3(bad_p, device='cpu')

            # 删除骨干 key -> 必须报 RuntimeError
            bad_p2 = Path(tmp) / 'bad2.pt'
            blob2 = torch.load(p, map_location='cpu', weights_only=False)
            blob2['actor_state_dict'].pop('gate_head.0.weight', None)
            torch.save(blob2, bad_p2)
            with self.assertRaises(RuntimeError):
                mdl.load_actor_bundle_v3(bad_p2, device='cpu')

    def test_two_step_gradient_smoke_and_param_budget(self):
        v4 = mdl.load_actor_bundle_v3(str(t95.RUN_G), device='cpu', target_arch='v4')
        adapter_params = sum(p.numel() for p in v4.mech_adapter.parameters())
        self.assertLessEqual(adapter_params, 150_000)

        # 冻结 V32 骨干，仅训练 mech_adapter
        for name, p in v4.named_parameters():
            p.requires_grad_(name.startswith('mech_adapter.'))
        backbone_before = {
            name: p.detach().clone()
            for name, p in v4.named_parameters()
            if not name.startswith('mech_adapter.')
        }
        v4.train()
        opt = torch.optim.AdamW(v4.mech_adapter.parameters(), lr=1e-3)

        env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), 0, t95.SEEDS[0])
        b99 = obs.extract_public_obs_v3(env.game, 0, env.tracker, version='b99')
        obs_t = mdl.collate_public_obs_v3([b99])
        mk = torch.tensor([obs.legal_mask(env.legal_commands(0))], dtype=torch.bool)
        # 构造覆盖全部合法动作（含技能与换宠）的均匀软目标，检验全部 5 个输出层均获非零梯度
        target_p = mk.float() / mk.float().sum(dim=-1, keepdim=True).clamp(min=1.0)

        # 第 1 步：验证 5 个零初始化输出层全有非零梯度
        opt.zero_grad()
        out1 = v4.forward_distill_seq(obs_t, mk)
        loss1 = -(target_p * out1['log_probs_legal']).sum(dim=-1).mean()
        loss1.backward()
        out_layers = ('unit_out', 'relation_out', 'skill_delta', 'gate_delta', 'switch_delta')
        for lname in out_layers:
            mod = getattr(v4.mech_adapter, lname)
            self.assertGreater(float(mod.weight.grad.abs().sum().item()), 0.0, f'{lname} 第1步梯度为0')
        opt.step()

        # 第 2 步：输出层非零后，验证内层编码器与 resource_emb 全有非零梯度
        opt.zero_grad()
        out2 = v4.forward_distill_seq(obs_t, mk)
        loss2 = -(target_p * out2['log_probs_legal']).sum(dim=-1).mean()
        loss2.backward()
        for ename in ('unit_encoder', 'relation_encoder', 'action_encoder', 'resource_emb'):
            mod = getattr(v4.mech_adapter, ename)
            g_sum = sum(float(p.grad.abs().sum().item()) for p in mod.parameters() if p.grad is not None)
            self.assertGreater(g_sum, 0.0, f'{ename} 第2步梯度为0')
        opt.step()

        # 验证冻结骨干逐字节不变
        for name, old_t in backbone_before.items():
            cur_t = dict(v4.named_parameters())[name].detach()
            self.assertTrue(torch.equal(cur_t, old_t), f'骨干参数 {name} 被意外修改')

    def test_counterfactual_32_plus_pairs_incl_12_salem(self):
        """覆盖 B95 全部 9 机制组，总计 >= 32 对（含塞勒姆咏叹调/宣叙调 >= 12 对）。"""
        def run_pair(group, mutate_fn, expected_key, idx_check, *, foe_group=None, field_setup=None, post_fn=None):
            own = t95.team(group)
            foe = t95.team(foe_group) if foe_group else self.teams[10]
            e_a = _make_env(self.pool, own, foe, 0, 99500)
            e_b = _make_env(self.pool, own, foe, 0, 99500)
            if field_setup:
                field_setup(e_a); field_setup(e_b)
            mutate_fn(e_b)
            oa = obs.extract_public_obs_v3(e_a.game, 0, e_a.tracker, version='b99')
            ob = obs.extract_public_obs_v3(e_b.game, 0, e_b.tracker, version='b99')
            _assert_mask_contract(self, oa)
            _assert_mask_contract(self, ob)
            va = np.asarray(oa[expected_key], dtype=np.float32)
            vb = np.asarray(ob[expected_key], dtype=np.float32)
            changed = bool(idx_check(va, vb, oa, ob))
            self.assertTrue(changed, f'反事实未改变预期字段: {group} {expected_key}')
            if post_fn:
                post_fn(oa, ob)
            return True

        def set_field(env, name):
            from effects import Board
            from rules28 import ground
            g = ground(name, 5)
            env.game.board = Board((g, g))
            env.game.fields = env.game.board.common()

        salem_pairs = 0
        total_pairs = 0

        # --- 塞勒姆 咏叹调 / 宣叙调 (14 对) ---
        for grp in ('咏叹调', '宣叙调'):
            # 1-2: 旋律 0 -> 2
            run_pair(grp, lambda e: e.game.memory[0][0].update(melody=2), 'unit_mechanisms',
                     lambda a, b, *_: a[0, 1] != b[0, 1] and a[0, 4] != b[0, 4]); salem_pairs += 1; total_pairs += 1
            # 3-4: 歌曲 0 -> 2
            run_pair(grp, lambda e: e.game.memory[0][0].update(songs=2), 'unit_mechanisms',
                     lambda a, b, *_: a[0, 7] != b[0, 7]); salem_pairs += 1; total_pairs += 1
            # 5-6: 魅惑标记
            run_pair(grp, lambda e: e.game.memory[0][0].update(charmed_targets=[0]), 'target_relations',
                     lambda a, b, *_: a[0, 0, 3] != b[0, 0, 3] and a[0, 0, 4] != b[0, 0, 4]); salem_pairs += 1; total_pairs += 1
            # 7-8: 同目标连续对位 0 -> 2
            run_pair(grp, lambda e: setattr(e.tracker, 'same_target_turns', [2, 2]), 'target_relations',
                     lambda a, b, *_: a[0, 0, 0] != b[0, 0, 0]); salem_pairs += 1; total_pairs += 1
            # 9-10: 免控余期 0 -> 5
            run_pair(grp, lambda e: e.game.memory[0][0]['local'].update(immune=e.game.turn + 4), 'unit_mechanisms',
                     lambda a, b, *_: a[0, 14] != b[0, 14]); salem_pairs += 1; total_pairs += 1
            # 11-12: 连续站场回合 0 -> 3
            run_pair(grp, lambda e: setattr(e.tracker, 'turns_on_field', [3, 0]), 'unit_mechanisms',
                     lambda a, b, *_: a[0, 13] != b[0, 13]); salem_pairs += 1; total_pairs += 1
            # 13-14: 星云天气边界影响 action_conditions 同类替换/建立
            run_pair(grp, lambda e: set_field(e, '星云'), 'action_conditions',
                     lambda a, b, *_: not np.array_equal(a[:, 4:7], b[:, 4:7])); salem_pairs += 1; total_pairs += 1

        # --- 厄影潘多拉 (3 对) ---
        run_pair('厄影潘多拉', lambda e: e.game.memory[0][0].update(mana=3), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 1] != b[0, 1]); total_pairs += 1
        run_pair('厄影潘多拉', lambda e: e.game.memory[0][0]['local'].update(huanyu_next_power=1), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 20] != b[0, 20]); total_pairs += 1
        run_pair('厄影潘多拉', lambda e: e.game.memory[0][0]['local'].update(follow=[1, 1]), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 17] != b[0, 17]); total_pairs += 1

        # --- 巴哈姆特 (3 对) ---
        run_pair('巴哈姆特', lambda e: e.game.memory[0][0].update(gangqi=2), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 1] != b[0, 1]); total_pairs += 1
        run_pair('巴哈姆特', lambda e: e.game.memory[0][0].update(gangqi_targets={'0': 2}), 'target_relations',
                 lambda a, b, *_: a[0, 0, 3] != b[0, 0, 3] and a[0, 0, 4] != b[0, 0, 4]); total_pairs += 1
        run_pair('巴哈姆特', lambda e: e.game.memory[0][0]['local'].update(extra_pp=e.game.turn + 2), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 21] != b[0, 21]); total_pairs += 1

        # --- 弥迹辛西娅 (3 对) ---
        run_pair('弥迹辛西娅', lambda e: e.game.memory[0][0]['foe_buds']['0'].update(nourished=3), 'target_relations',
                 lambda a, b, *_: a[0, 0, 3] != b[0, 0, 3] and a[0, 0, 4] != b[0, 0, 4]); total_pairs += 1
        run_pair('弥迹辛西娅', lambda e: e.game.memory[0][0]['foe_buds']['0'].update(nourished=3, plucked=True), 'target_relations',
                 lambda a, b, *_: a[0, 0, 5] != b[0, 0, 5]); total_pairs += 1
        run_pair('弥迹辛西娅', lambda e: e.game.memory[0][0].update(plucked_count=2), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 1] != b[0, 1]); total_pairs += 1

        # --- 琴澜鸣鹤 (3 对) ---
        run_pair('琴澜鸣鹤', lambda e: e.game.memory[0][0].update(resonance=3), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 1] != b[0, 1]); total_pairs += 1
        run_pair('琴澜鸣鹤', lambda e: set_field(e, '瘴气'), 'action_conditions',
                 lambda a, b, *_: not np.array_equal(a[:, 4:7], b[:, 4:7])); total_pairs += 1
        run_pair('琴澜鸣鹤', lambda e: e.game.pp[0][0].__setitem__(0, 0), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 22] != b[0, 22]); total_pairs += 1

        # --- 砾尊狂狮 (3 对) ---
        run_pair('砾尊狂狮', lambda e: e.game.memory[0][0].update(baiduo=3), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 1] != b[0, 1]); total_pairs += 1
        run_pair('砾尊狂狮', lambda e: e.game.memory[0][0].update(douqi=60), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 7] != b[0, 7]); total_pairs += 1
        run_pair('砾尊狂狮', lambda e: e.game.memory[0][0]['local'].update(aodou_entry_uses=0), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 12] != b[0, 12]); total_pairs += 1

        # --- 美狄亚 (2 对) ---
        run_pair('美狄亚', lambda e: e.game.pp[0][0].__setitem__(2, 1), 'action_conditions',
                 lambda a, b, *_: a[2, 12] != b[2, 12]); total_pairs += 1
        run_pair('美狄亚', lambda e: setattr(e.game.battle.teams[0].front, 'locked', True), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 16] != b[0, 16]); total_pairs += 1

        # --- 艾莉丝贝斯 (3 对) ---
        run_pair('艾莉丝贝斯', lambda e: e.game.memory[0][0].update(rewind_left=1), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 1] != b[0, 1]); total_pairs += 1
        run_pair('艾莉丝贝斯', lambda e: e.game.memory[0][0].update(rewind_left=0), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 23] != b[0, 23]); total_pairs += 1
        run_pair('艾莉丝贝斯', lambda e: e.game.memory[0][0]['local'].update(negative=e.game.turn + 3), 'unit_mechanisms',
                 lambda a, b, *_: a[0, 15] != b[0, 15]); total_pairs += 1

        self.assertGreaterEqual(salem_pairs, 12)
        self.assertGreaterEqual(total_pairs, 32)

    def test_zero_leak_256_perturbations_plus_positive_control(self):
        rng = random.Random(202699)
        n_groups = 0
        for t_idx in range(16):
            for side in (0, 1):
                for p_round in range(8):  # 16 * 2 * 8 = 256 组
                    seed = 99200 + t_idx * 100 + p_round
                    foe_i = (t_idx + 7 + p_round) % len(self.teams)
                    env = _make_env(self.pool, self.teams[t_idx], self.teams[foe_i], side, seed, obs_version='b99')
                    g = env.game
                    opp = 1 - side
                    base_pub = obs.extract_public_obs_v3(g, side, env.tracker, version='b99')
                    _assert_mask_contract(self, base_pub)
                    base_belief = s3.build_belief_state(g, side, env.tracker, world_profile='mid', sim_seed=777 + seed)
                    base_b_pub = obs.extract_public_obs_v3(base_belief, side, env.tracker, version='b99')

                    # 扰动敌方五维 / EV / 亲密 / 私有计数 / 未公开选招 / RNG
                    g_mut = copy.deepcopy(g)
                    new_opp = tuple(
                        replace(
                            p,
                            attack=rng.randint(1, 999),
                            defense=rng.randint(1, 999),
                            magic=rng.randint(1, 999),
                            resist=rng.randint(1, 999),
                            speed=rng.randint(1, 999),
                            ev=(rng.randint(0, 252),) * 6,
                            intimacy=rng.randint(0, 100),
                        )
                        for p in g_mut.spec[opp]
                    )
                    g_mut.spec = (g_mut.spec[0], new_opp) if side == 0 else (new_opp, g_mut.spec[1])
                    g_mut.memory[opp][0]['private_secret_cnt'] = rng.randint(1, 99)
                    g_mut.memory[opp][0]['local']['cast_priority'] = rng.randint(1, 15)
                    g_mut.selected = [None, rng.randint(0, 3)] if side == 0 else [rng.randint(0, 3), None]
                    g_mut.rng = random.Random(rng.randint(1, 10**9))

                    mut_pub = obs.extract_public_obs_v3(g_mut, side, env.tracker, version='b99')
                    self.assertEqual(base_pub, mut_pub, f'泄露于 t={t_idx} side={side} r={p_round}')
                    mut_belief = s3.build_belief_state(g_mut, side, env.tracker, world_profile='mid', sim_seed=777 + seed)
                    mut_b_pub = obs.extract_public_obs_v3(mut_belief, side, env.tracker, version='b99')
                    self.assertEqual(base_b_pub, mut_b_pub)
                    n_groups += 1
        self.assertGreaterEqual(n_groups, 256)

        # 对典型局面校验策略概率、收益矩阵、确定性选招完全一致
        env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), 0, t95.SEEDS[0])
        g = env.game
        ag1 = s3.SearchAgentV3(self.run_g_v4, depth=1, num_worlds=1, obs_version='b99', seed=888, time_budget_ms=5000.0)
        ag1.reset()
        a1 = ag1.select_action(g, 0, env.tracker, env.legal_commands(0), deterministic=True)
        i1 = ag1.last_search_info

        g.spec = (g.spec[0], tuple(replace(p, attack=999, defense=1, magic=999, resist=1, speed=999, ev=(252,)*6, intimacy=100) for p in g.spec[1]))
        g.memory[1][0]['private_token'] = 42
        g.rng = random.Random(999999)
        ag2 = s3.SearchAgentV3(self.run_g_v4, depth=1, num_worlds=1, obs_version='b99', seed=888, time_budget_ms=5000.0)
        ag2.reset()
        a2 = ag2.select_action(g, 0, env.tracker, env.legal_commands(0), deterministic=True)
        i2 = ag2.last_search_info
        self.assertEqual(a1, a2)
        self.assertEqual(i1['cmd'], i2['cmd'])
        np.testing.assert_allclose(i1['search_policy_probs'], i2['search_policy_probs'], atol=1e-6)
        np.testing.assert_allclose(i1['payoff_matrix'], i2['payoff_matrix'], atol=1e-6)

        # 阳性对照：改变公开事件（敌方 HP 下降）必须改变观测
        pub_orig = obs.extract_public_obs_v3(g, 0, env.tracker, version='b99')
        g.battle.teams[1].front.hp = max(1, g.battle.teams[1].front.hp - 123)
        pub_pos = obs.extract_public_obs_v3(g, 0, env.tracker, version='b99')
        self.assertNotEqual(pub_orig, pub_pos)

    def test_speed_inference_tightened_for_priority_hooks(self):
        # 含 priority_bonus 覆写的宠物（如 塞勒姆 / 巴哈姆特）必须禁止收窄速度区间
        env = _make_env(self.pool, t95.team('咏叹调'), t95.team('巴哈姆特'), 0, 99801, obs_version='b99')
        self.assertFalse(obs._can_safely_infer_speed(env.game, 0, 0))
        # 对有临时 '先手' 修正的宠物同样禁止收窄
        env.game.battle.teams[0].front.modifiers.setdefault('先手', []).append((1, 0))
        self.assertFalse(obs._can_safely_infer_speed(env.game, 0, 0))

    def test_env_search_eval_obs_version_passthrough(self):
        with self.assertRaises(ValueError):
            LadderBattleEnvV3(obs_version='invalid')
        with self.assertRaises(ValueError):
            s3.SearchAgentV3(self.run_g_v4, obs_version='invalid')
        args = eval_search_v3.parse_args(['--obs-version', 'b99', '--opp-obs-version', 'b95'])
        cfg = eval_search_v3._base_cfg(args)
        self.assertEqual(cfg['obs_version'], 'b99')
        self.assertEqual(cfg['opp_obs_version'], 'b95')
        self.assertIn('_b99', eval_search_v3._ablation_suffix(cfg))
        self.assertIn('_opp_b95', eval_search_v3._ablation_suffix(cfg))

    def test_b99b_schema_v4_roundtrip_and_mask_validation(self):
        from ai_v3 import distill_schema_v3 as ds

        env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), 0, t95.SEEDS[0])
        views = {v: obs.extract_public_obs_v3(env.game, 0, env.tracker, version=v) for v in ('legacy', 'b95', 'b99')}
        hashes = {v: ds.compute_public_root_hash(views[v]) for v in views}
        self.assertEqual(len(set(hashes.values())), 1)

        ag = s3.SearchAgentV3(self.run_g_v32, depth=1, num_worlds=1, obs_version='legacy', seed=123, time_budget_ms=5000.0)
        ag.reset()
        a0 = ag.select_action(env.game, 0, env.tracker, env.legal_commands(0), deterministic=True)
        si = ag.last_search_info
        rec = ds.build_distill_record(
            views['b99'], 0, 0, si,
            final_outcome=1.0,
            scene_tags=['natural'],
            pre_scene_tags=['natural'],
            executed_action=int(a0),
            obs_views=views,
            game_id=0, pair_id=0, split_group=0, viewer_side=0,
            public_root_hash=hashes['legacy'],
        )
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / 'shard_000.npz'
            ds.save_distill_shard(sp, [rec])
            loaded, meta = ds.load_distill_shard(sp, obs_view='b99')
            self.assertEqual(meta['schema_version'], ds.SCHEMA_VERSION_V4)
            self.assertEqual(sorted(meta['views']), ['b95', 'b99', 'legacy'])
            self.assertEqual(loaded[0]['public_root_hash'], hashes['legacy'])
            _assert_mask_contract(self, loaded[0]['obs_views']['b99'])
            with np.load(str(sp), allow_pickle=False) as raw:
                for bk in m99.B99_BOOL_KEYS:
                    self.assertEqual(raw[f'obs_b99__{bk}'].dtype, np.bool_)

        # 注入非法 (applicable=0, known=1) 必须被拒绝
        bad_views = copy.deepcopy(views)
        bad_views['b99']['unit_mechanisms_applicable'][0][0] = False
        bad_views['b99']['unit_mechanisms_known'][0][0] = True
        with self.assertRaises(ValueError):
            ds.build_distill_record(bad_views['b99'], 0, 0, si, obs_views=bad_views)

    def test_b99b_generate_exact_games_teacher_argmax_and_s3_training(self):
        from ai_v3 import distill_train_v3 as dt, generate_distill_v3 as gd

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            data_dir = td / 'data'
            # 验证 --target-steps 0 --max-games 2 精确采集 2 局 balanced + teacher_argmax + b98_search
            mf = gd.generate_dataset(
                checkpoint=str(t95.RUN_G),
                opp_checkpoint=str(t95.RUN_G),
                out_dir=data_dir,
                target_steps=0,
                max_games=2,
                start_seed=61000,
                max_turns=12,
                depth=1,
                worlds=1,
                time_budget_ms=2000.0,
                teacher_obs_version='legacy',
                student_obs_version='b99',
                record_views='legacy,b95,b99',
                teacher_side='balanced',
                exec_mode='teacher_argmax',
                opp_type='b98_search',
                shard_games=2,
                workers=1,
            )
            self.assertEqual(mf['schema_version'], 'v4_b99_1')
            self.assertEqual(mf['total_games'], 2)
            self.assertEqual(mf['sim_errs'], 0)

            # v4_b99_1 下强锁 pre + nash：传入 prior 必须显式报错
            with self.assertRaises(ValueError):
                dt._load_distill_dir(data_dir, torch.device('cpu'), obs_version='b99', scene_tag_mode='pre', ev_source='prior')
            with self.assertRaises(ValueError):
                dt._load_distill_dir(data_dir, torch.device('cpu'), obs_version='b99', scene_tag_mode='orig', ev_source='nash')

            # teacher_argmax 验证每条监督步 executed_action == chosen_action
            from ai_v3 import distill_schema_v3 as ds
            recs, _ = ds.load_distill_shard(data_dir / 'shard_000.npz', obs_view='b99')
            for r in recs:
                if r['supervise_search']:
                    self.assertEqual(r['executed_action'], r['chosen_action'])
                self.assertEqual(r['split_group'], 0)  # balanced 2 局同 pair_id=0

            # 追加一个不同 split_group 的副本验证切分无重叠 + S3 两 epoch 冻结规则
            rec_grp1 = []
            for r in recs:
                rc = copy.deepcopy(r)
                rc['episode_id'] += 10
                rc['split_group'] = 1
                rc['pair_id'] = 1
                rc['game_id'] += 10
                rec_grp1.append(rc)
            ds.save_distill_shard(data_dir / 'shard_001.npz', rec_grp1, schema_version='v4_b99_1')
            tr, va = dt._load_distill_dir(data_dir, torch.device('cpu'), obs_version='b99', scene_tag_mode='pre', ev_source='nash')
            self.assertIsNotNone(va)
            self.assertTrue(set(tr['split_groups']).isdisjoint(set(va['split_groups'])))
            for bk in m99.B99_BOOL_KEYS:
                self.assertEqual(tr['obs'][bk].dtype, torch.bool)

            out_pt = td / 's3_v4.pt'
            args = dt.parse_args([
                '--data-dir', str(data_dir),
                '--init-checkpoint', str(t95.RUN_G),
                '--human-demos', '',
                '--out', str(out_pt),
                '--obs-version', 'b99',
                '--arch', 'v4',
                '--train-stage', 'S3',
                '--scene-tag-mode', 'pre',
                '--ev-source', 'nash',
                '--epochs', '2',
                '--device', 'cpu',
            ])
            res = dt.train_distill(args)
            self.assertTrue(res['s3_ep1_heads_unchanged'])
            self.assertEqual(res['frozen_tensors_changed'], [])
            self.assertTrue(res['adapter_changed'])
            reloaded = mdl.load_actor_bundle_v3(out_pt, device='cpu')
            self.assertEqual(reloaded.arch, 'v4')
            self.assertEqual(reloaded.obs_version, 'b99')
            self.assertEqual(reloaded.schema_hash, m99.B99_SCHEMA_HASH)
            self.assertEqual(reloaded.mechanism_vocab_hash, m99.MECHANISM_VOCAB_HASH)
            self.assertTrue(bool(reloaded.base_checkpoint_sha256))

    def test_b99b_extract_demos_pack_and_replay_mask(self):
        from ai_v3 import extract_demos_v3 as ed

        env = t95.fixture(next(q for q in t95.tasks() if q.goal == '空场成歌'), 0, t95.SEEDS[0])
        pub = obs.extract_public_obs_v3(env.game, 0, env.tracker, version='b99')
        masked = ed._mask_unobservable_replay_b99(copy.deepcopy(pub))
        _assert_mask_contract(self, masked)
        for slot in range(6, 12):
            for dim in (12, 17, 18, 20):
                self.assertFalse(masked['unit_mechanisms_known'][slot][dim])
                self.assertEqual(masked['unit_mechanisms'][slot][dim], 0.0)
        packed = ed._pack_samples([{
            'obs': masked,
            'mask': obs.legal_mask(env.legal_commands(0)),
            'action': 0,
            'opp_action': -1,
            'weight': 1.0,
            'episode_id': 0,
            'step_idx': 0,
            'supervise_mask': True,
        }])
        for bk in m99.B99_BOOL_KEYS:
            self.assertEqual(packed[bk].dtype, np.bool_)


if __name__ == '__main__':
    unittest.main()
