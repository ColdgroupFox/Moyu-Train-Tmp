"""Roco AI V3.1 明牌 6v6 通用对战环境、面板反推与训练模块（独立于 D2/ai_v2/）。"""
from ai_v3.bots_v3 import SwitchPressBot
from ai_v3.env_v3 import (
    LadderBattleEnvV3,
    SubprocLadderVecEnvV3,
    compute_potential,
    compute_team_resource_value,
)
from ai_v3.obs_v3 import (
    ACTION_DIM,
    ACTION_MEM_DIM_V3,
    ACTIVE_SKILL_FEAT_DIM_V3,
    GLOBAL_FEAT_DIM_V3,
    HISTORY_LEN,
    HISTORY_STEP_DIM,
    MATCHUP_FEAT_DIM,
    SLOT_FEAT_DIM_V3,
    TALENT_VOCAB,
    TALENT_VOCAB_SIZE,
    EventTrackerV3,
    compute_matchup_6x6,
    extract_public_obs_v3,
    read_realtime_mechanisms,
)
from ai_v3.panel_infer_v3 import (
    PANEL_INFER_PER_SLOT_DIM,
    PanelInferV3,
    stage_multiplier,
)
from ai_v3.skill_meta_v3 import (
    SKILL_SEMANTIC_DIM,
    get_skill_semantic,
    is_clear_boost_skill,
    is_guard_skill,
    is_offense_skill,
)

__all__ = [
    'ACTION_DIM',
    'ACTION_MEM_DIM_V3',
    'ACTIVE_SKILL_FEAT_DIM_V3',
    'GLOBAL_FEAT_DIM_V3',
    'HISTORY_LEN',
    'HISTORY_STEP_DIM',
    'MATCHUP_FEAT_DIM',
    'PANEL_INFER_PER_SLOT_DIM',
    'SKILL_SEMANTIC_DIM',
    'SLOT_FEAT_DIM_V3',
    'SwitchPressBot',
    'TALENT_VOCAB',
    'TALENT_VOCAB_SIZE',
    'EventTrackerV3',
    'LadderBattleEnvV3',
    'PanelInferV3',
    'SubprocLadderVecEnvV3',
    'compute_matchup_6x6',
    'compute_potential',
    'compute_team_resource_value',
    'extract_public_obs_v3',
    'get_skill_semantic',
    'is_clear_boost_skill',
    'is_guard_skill',
    'is_offense_skill',
    'read_realtime_mechanisms',
    'stage_multiplier',
]

try:
    from ai_v3.distill_train_v3 import (
        build_calibrated_distill_targets,
        compute_distill_sample_weight,
        compute_masked_hierarchical_distill_loss,
        compute_scene_weight,
        evaluate_model_full_offline,
    )
    __all__.extend([
        'build_calibrated_distill_targets',
        'compute_distill_sample_weight',
        'compute_masked_hierarchical_distill_loss',
        'compute_scene_weight',
        'evaluate_model_full_offline',
    ])
except Exception:
    pass

try:
    from ai_v3.distill_schema_v3 import (
        SCHEMA_VERSION,
        build_distill_record,
        derive_round1_dataset,
        detect_scene_tags,
        generate_distill_smoke,
        load_distill_shard,
        recompute_pre_action_scene_tags_from_obs,
        reconstruct_nash_from_record,
        save_distill_shard,
        validate_distill_record,
    )
    __all__.extend([
        'SCHEMA_VERSION',
        'build_distill_record',
        'derive_round1_dataset',
        'detect_scene_tags',
        'generate_distill_smoke',
        'load_distill_shard',
        'recompute_pre_action_scene_tags_from_obs',
        'reconstruct_nash_from_record',
        'save_distill_shard',
        'validate_distill_record',
    ])
except Exception:
    pass

try:
    from ai_v3.eval_search_v3 import compute_paired_seed_comparison, compute_single_tier_vs_half_ci
    __all__.extend(['compute_paired_seed_comparison', 'compute_single_tier_vs_half_ci'])
except Exception:
    pass

try:
    from ai_v3.public_value_v3 import (
        PUBLIC_OBS_VERSION,
        PUBLIC_VALUE_LEAF_SCALE,
        PublicValueHeadV3,
        compute_actor_state_sha256,
        compute_file_sha256,
        load_public_value_head,
        save_public_value_head,
    )
    __all__.extend([
        'PUBLIC_OBS_VERSION',
        'PUBLIC_VALUE_LEAF_SCALE',
        'PublicValueHeadV3',
        'compute_actor_state_sha256',
        'compute_file_sha256',
        'load_public_value_head',
        'save_public_value_head',
    ])
except Exception:
    pass

try:
    from ai_v3.search_v3 import (
        SearchAgentV3,
        build_belief_state,
        evaluate_state_v3,
        solve_simultaneous_game,
    )
    __all__.extend([
        'SearchAgentV3',
        'build_belief_state',
        'evaluate_state_v3',
        'solve_simultaneous_game',
    ])
except Exception:
    pass

try:
    from ai_v3.model_v3 import (
        UniversalBattleACV3,
        UniversalBattleACV32,
        build_model_v3,
        collate_public_obs_v3,
        load_actor_bundle_v3,
        slice_public_obs_v3,
        stack_public_obs_seq_v3,
    )
    __all__.extend([
        'UniversalBattleACV3',
        'UniversalBattleACV32',
        'build_model_v3',
        'collate_public_obs_v3',
        'load_actor_bundle_v3',
        'slice_public_obs_v3',
        'stack_public_obs_seq_v3',
    ])
except Exception:
    pass
