"""D2 洛克天梯 AI 训练与实战推理模块。"""
from ai.team_preset import MIRROR_16_SPECS, MIRROR_PET_NAMES, build_mirror_team
from ai.obs import (
    ACTION_DIM,
    ACTIONS,
    PRIVILEGED_OBS_DIM,
    PUBLIC_OBS_DIM,
    action_to_idx,
    extract_privileged_obs,
    extract_public_obs,
    idx_to_action,
    legal_mask,
    summarize_turn_events,
)
from ai.env import MirrorBattleEnv, SubprocMirrorVecEnv
from ai.bots import HeuristicBot, RandomBot

__all__ = [
    'ACTION_DIM',
    'ACTIONS',
    'HeuristicBot',
    'MIRROR_16_SPECS',
    'MIRROR_PET_NAMES',
    'MirrorBattleEnv',
    'PRIVILEGED_OBS_DIM',
    'PUBLIC_OBS_DIM',
    'RandomBot',
    'SubprocMirrorVecEnv',
    'action_to_idx',
    'build_mirror_team',
    'extract_privileged_obs',
    'extract_public_obs',
    'idx_to_action',
    'legal_mask',
    'summarize_turn_events',
]
