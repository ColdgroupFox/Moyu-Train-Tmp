"""通用多宠 16 费天梯 AI 环境与 Stage 1 训练全链路（与旧版 D2/ai/ 完全隔离）。"""
from ai_v2.bots_v2 import HeuristicBotV2, RandomBotV2
from ai_v2.env_v2 import LadderBattleEnv, SubprocLadderVecEnv
from ai_v2.obs_v2 import (
    ACTION_DIM,
    ACTIONS,
    DELTA_DIM,
    ENV_VOCAB,
    ENV_VOCAB_SIZE,
    GLOBAL_FEAT_DIM,
    PET_VOCAB,
    PET_VOCAB_SIZE,
    PRIVILEGED_OBS_DIM,
    SKILL_VOCAB,
    SKILL_VOCAB_SIZE,
    SLOT_FEAT_DIM,
    STAGE_KEYS,
    STATUSES,
    TYPE_VOCAB,
    TYPE_VOCAB_SIZE,
    WEATHER_VOCAB,
    WEATHER_VOCAB_SIZE,
    PublicBattleTracker,
    action_to_idx,
    extract_privileged_obs_v2,
    extract_public_obs_v2,
    idx_to_action,
    legal_mask,
    summarize_turn_events_v2,
    zero_delta,
)
from ai_v2.team_pool import (
    DEFAULT_META_PATH,
    PetCatalog,
    PetEntry,
    TeamPool,
    get_catalog,
    validate_team_spec,
)

__all__ = [
    'ACTION_DIM',
    'ACTIONS',
    'DEFAULT_META_PATH',
    'DELTA_DIM',
    'ENV_VOCAB',
    'ENV_VOCAB_SIZE',
    'GLOBAL_FEAT_DIM',
    'HeuristicBotV2',
    'LadderBattleEnv',
    'PET_VOCAB',
    'PET_VOCAB_SIZE',
    'PRIVILEGED_OBS_DIM',
    'PetCatalog',
    'PetEntry',
    'PublicBattleTracker',
    'RandomBotV2',
    'SKILL_VOCAB',
    'SKILL_VOCAB_SIZE',
    'SLOT_FEAT_DIM',
    'STAGE_KEYS',
    'STATUSES',
    'SubprocLadderVecEnv',
    'TYPE_VOCAB',
    'TYPE_VOCAB_SIZE',
    'TeamPool',
    'WEATHER_VOCAB',
    'WEATHER_VOCAB_SIZE',
    'action_to_idx',
    'extract_privileged_obs_v2',
    'extract_public_obs_v2',
    'get_catalog',
    'idx_to_action',
    'legal_mask',
    'summarize_turn_events_v2',
    'validate_team_spec',
    'zero_delta',
]

try:
    from ai_v2.model_v2 import (
        UniversalBattleAC,
        collate_public_obs,
        load_actor_bundle,
        slice_public_obs,
        stack_public_obs_seq,
    )
    __all__.extend([
        'UniversalBattleAC',
        'collate_public_obs',
        'load_actor_bundle',
        'slice_public_obs',
        'stack_public_obs_seq',
    ])
except Exception:
    # 无 PyTorch 环境仍可正常导入纯规则/环境模块
    pass
