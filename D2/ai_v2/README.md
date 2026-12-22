# `D2/ai_v2/` — 通用多宠 16 费天梯 AI 环境骨架

与旧版固定 6 宠镜像环境 `D2/ai/` 完全解耦隔离，为后续通用多宠 PPO/自对弈训练与大模型败局复盘提供零泄露、高鲁棒地基。

## 目录结构

| 文件 | 职责 |
|---|---|
| `meta_teams.json` | 配置化强队模板库（首批 8 套精确 16 费队伍，含 4 套实机排位录像阵容）+ 32 只天梯主力宠池 `meta_pool_pets` |
| `team_pool.py` | 只读 SQLite 目录缓存 `PetCatalog`、16 费校验器 `validate_team_spec()`、三种采样模式 `TeamPool` |
| `obs_v2.py` | 通用词表（`PET`/`SKILL`/`TYPE`/`WEATHER`/`ENV`）、战争迷雾追踪器 `PublicBattleTracker`、零泄露公开观测、独立特权 Critic 观测、11 维动作掩码 |
| `env_v2.py` | 通用对战环境 `LadderBattleEnv`（含 `fast_step`、手选补位、战报导出）与带单局异常捕获的并行环境 `SubprocLadderVecEnv` |
| `__init__.py` | 统一导出接口与维度/词表常量 |

## 三种阵容采样模式

- `meta_teams`：从 `meta_teams.json` 按权重抽取主流 16 费强队模板。
- `meta_pool`：按 `mutate_prob` 概率对模板替换 1–2 只同费宠变阵，或从 32 只主力池直接采样 6 宠 16 费阵容。
- `full_pool`：从全部 `178` 只已注册宠物中按费用分桶随机化采样 6 宠精确 16 费阵容（支持 `randomize_skills=True` 随机配招与血脉）。

> 扩充强队只需向 `meta_teams.json` 的 `teams` 数组追加条目（每队 6 宠、总费 `16`），启动时 `TeamPool` 会自动校验宠名、技能合法性、血脉合法性与费用约束。

## 观测零泄露与修复清单

- **ID Embedding 词表**：索引 `0` 永久保留给 `UNK / 未暴露 / 空`。
- **严格战争迷雾（`PublicBattleTracker`）**：
  - 未登场敌宠：`pet_id=0`、`type_ids=[0,0]`、`skill_ids=[0,0,0,0]`、`slot_feats` 全 `0.0`。
  - 已登场敌宠的**未暴露技能槽**：仅在对手实际发动该格技能后才加入 `exposed_foe_skills`，此前 `skill_id=0` 且 PP/上限/致盲全 `0.0`。
  - 敌方隐藏标志隔离：`non_lead_enter`、`rewound_this_stay`、`rewind_left`、`yingkong_next_prio`、`yaojie_next_nebula`、`liuyun_resist_next`、`foe_stay_turns`、`anyue_mode`、`saved`、`started`、`power_weak` 等全部仅放在 `extract_privileged_obs_v2()`（Critic 专用）。
- **已修复的旧 `obs.py` 死键**：
  - 致盲统一读取 `mem['blind']`、`loc['blind_turns']`、`loc['kefa_blind_slot']`。
  - 防护键名改用真实有效的 `'zhengui'` 等，移除无效的 `'zhengui_guard'`、`'xilun_guard'`、`'blood_immune_used'`。

## 可读战报导出（供大模型复盘）

```python
from ai_v2 import LadderBattleEnv

env = LadderBattleEnv(mode='meta_teams', record_log=True, seed=42)
pub, priv, masks = env.reset()
# ... step loop ...
md = env.format_battle_report_md()
```
