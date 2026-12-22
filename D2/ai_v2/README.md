# `D2/ai_v2/` — 通用多宠 16 费天梯 AI（环境 + 强规则教官 + Stage 1 训练全链路）

与旧版固定 6 宠镜像环境 `D2/ai/` 完全解耦隔离。

## 目录结构

| 文件 | 职责 |
|---|---|
| `meta_teams.json` | 36 套严格合法 16 费阵容（8 套基准队 + 28 套来自 `mini_collect/results/roco_teams/all.json` 的真实天梯攻略队）+ 40 只高频主力宠池 `meta_pool_pets` |
| `import_roco_teams.py` | 只读解析 `mini_collect/results/roco_teams/all.json`、还原性格/努力值/天赋/亲密/守护兽/装备面板并幂等更新 `meta_teams.json` |
| `team_pool.py` | 只读 SQLite 目录缓存 `PetCatalog`、16 费校验器 `validate_team_spec()`、三种采样模式 `TeamPool` |
| `obs_v2.py` | 通用词表（`PET`/`SKILL`/`TYPE`/`WEATHER`/`ENV`）、战争迷雾追踪器 `PublicBattleTracker`、零泄露公开观测、独立 Critic 特权观测、11 维动作掩码 |
| `env_v2.py` | 通用对战环境 `LadderBattleEnv`（含 `fast_step`、手选补位、战报导出）与带单局异常捕获及内置教官对手的 `SubprocLadderVecEnv` |
| `bots_v2.py` | 零隐藏信息泄露的 `RandomBotV2` 与多宠通用强规则陪练 `HeuristicBotV2` |
| `model_v2.py` | `UniversalBattleAC`（ID Embedding 融合 + 残差编码 + GRU + 掩码策略头 + 非对称特权 Critic + `export_actor_bundle`） |
| `train_ppo_v2.py` | Stage 1 Recurrent Masked PPO 训练器（课程宠池 + `HeuristicBotV2` 教官 / PFSP 历史快照 / 自对弈混合 + 自动导出败局 Markdown 战报 + `--resume`） |
| `colab_train_v2.ipynb` | Colab Pro 一键拉取 `dev/merge37`、自检、冒烟与启动 Stage 1 GPU 长训笔记本 |

## 常用命令

```bash
# 重新校验/刷新 40 套真实天梯阵容覆盖率（只读预览）
python D2/ai_v2/import_roco_teams.py --dry-run

# 正式更新 meta_teams.json（幂等）
python D2/ai_v2/import_roco_teams.py

# 启动 Stage 1.5 通用多宠 PPO 训练（推荐在 Colab L4/T4 GPU 上运行）
python -u D2/ai_v2/train_ppo_v2.py \
  --pool-mode curriculum --meta-pool-ratio 0.2 \
  --coach-prob 0.45 --pfsp-prob 0.30 \
  --num-envs 8 --rollout-steps 128 --total-updates 2000 \
  --gamma 0.995 --gae-lambda 0.95 \
  --ent-start 0.02 --ent-end 0.01 --shaping-coef 0.03 \
  --eval-games 32 --save-dir D2/ai_v2/checkpoints --resume --device cuda
```

## 观测零泄露与修复清单

- **ID Embedding 词表**：索引 `0` 永久保留给 `UNK / 未暴露 / 空`。
- **严格战争迷雾（`PublicBattleTracker`）**：未登场敌宠全 `0`；已登场敌宠的未暴露技能槽仅在对手实际发动该格技能后才显露。
- **敌方隐藏标志隔离**：`non_lead_enter`、`rewound_this_stay`、`rewind_left`、`yingkong_next_prio`、`yaojie_next_nebula`、`liuyun_resist_next`、`foe_stay_turns`、`anyue_mode`、`saved`、`started`、`power_weak` 等全部仅用于 Critic `extract_privileged_obs_v2()`。
- **死键修复**：致盲统一读取 `mem['blind']`、`loc['blind_turns']`、`loc['kefa_blind_slot']`；防护统一读取 `'zhengui'` 等真实有效键。
