"""Batch 94: 纯公开胜负价值头（零特权信息泄露，独立保存/加载与 Actor 哈希严格绑定）。"""
import hashlib
from pathlib import Path
from typing import Any

import torch
import torch.nn as nn

PUBLIC_OBS_VERSION = 'v3_2_public_zero_leak_1'
PUBLIC_OBS_VERSION_BY_OBS = {
    'legacy': 'v3_2_public_zero_leak_1',
    'b95': 'v3_2_b95_public_zero_leak_1',
    'b99': 'v4_b99_public_zero_leak_1',
}
OBS_VERSION_BY_PUBLIC_OBS = {v: k for k, v in PUBLIC_OBS_VERSION_BY_OBS.items()}
PUBLIC_VALUE_LEAF_SCALE = 0.92


def public_obs_version_for(obs_version: str) -> str:
    """将观测短版本号 ('legacy'|'b95'|'b99') 映射到公开价值头绑定版本字符串。"""
    key = str(obs_version)
    if key in OBS_VERSION_BY_PUBLIC_OBS:
        return key
    if key not in PUBLIC_OBS_VERSION_BY_OBS:
        raise ValueError(f'未知 obs_version: {obs_version!r}，允许 {tuple(PUBLIC_OBS_VERSION_BY_OBS.keys())}')
    return PUBLIC_OBS_VERSION_BY_OBS[key]


def obs_version_from_public_obs(public_obs_version: str | None) -> str:
    """从公开价值头绑定版本字符串反查观测短版本号。"""
    if public_obs_version is None:
        raise ValueError('public_obs_version 为空')
    key = str(public_obs_version)
    if key in PUBLIC_OBS_VERSION_BY_OBS:
        return key
    if key not in OBS_VERSION_BY_PUBLIC_OBS:
        raise ValueError(f'未知 public_obs_version: {public_obs_version!r}')
    return OBS_VERSION_BY_PUBLIC_OBS[key]


def compute_file_sha256(path: str | Path) -> str:
    """计算文件完整 64 位小写 SHA-256。"""
    p = Path(path)
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def compute_actor_state_sha256(model: nn.Module) -> str:
    """对除 value_head. / public_value_head. 外的全部 Actor 参数做确定性 SHA-256。"""
    h = hashlib.sha256()
    sd = model.state_dict()
    for k in sorted(sd.keys()):
        if k.startswith('value_head.') or k.startswith('public_value_head.'):
            continue
        t = sd[k].detach().cpu().contiguous()
        h.update(k.encode('utf-8'))
        h.update(str(tuple(t.shape)).encode('utf-8'))
        h.update(str(t.dtype).encode('utf-8'))
        h.update(t.numpy().tobytes())
    return h.hexdigest()


class PublicValueHeadV3(nn.Module):
    """接在公开 GRU 输出 feat 上的轻量独立胜负价值头。

    输入: (..., in_dim) 公开 GRU 特征（V3.2 默认 256 维）。
    输出:
      - forward(feat) -> logits (...,)，BCEWithLogitsLoss 训练
      - predict_prob(feat) -> p = sigmoid(logit) in (0, 1)，估计己胜概率 + 0.5*平局概率
      - predict_leaf_value(feat) -> V_leaf = 0.92 * (2p - 1) in (-0.92, +0.92)
    """

    def __init__(self, in_dim: int, hidden_dim: int = 128, *, obs_version: str = 'legacy'):
        super().__init__()
        self.in_dim = int(in_dim)
        self.hidden_dim = int(hidden_dim)
        self.obs_version = obs_version_from_public_obs(obs_version)
        self.public_obs_version = public_obs_version_for(self.obs_version)
        self.net = nn.Sequential(
            nn.LayerNorm(self.in_dim),
            nn.Linear(self.in_dim, self.hidden_dim),
            nn.SiLU(),
            nn.Linear(self.hidden_dim, 1),
        )

    def forward(self, feat: torch.Tensor) -> torch.Tensor:
        return self.net(feat).squeeze(-1)

    def predict_prob(self, feat: torch.Tensor) -> torch.Tensor:
        return torch.sigmoid(self.forward(feat))

    def predict_leaf_value(self, feat: torch.Tensor) -> torch.Tensor:
        return PUBLIC_VALUE_LEAF_SCALE * (2.0 * self.predict_prob(feat) - 1.0)


def save_public_value_head(
    path: str | Path,
    head: PublicValueHeadV3,
    *,
    meta: dict[str, Any],
) -> Path:
    out_p = Path(path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if meta.get('public_obs_version'):
        pub_obs_ver = public_obs_version_for(meta['public_obs_version'])
    elif meta.get('obs_version'):
        pub_obs_ver = public_obs_version_for(meta['obs_version'])
    else:
        pub_obs_ver = str(getattr(head, 'public_obs_version', PUBLIC_OBS_VERSION))
    obs_ver = obs_version_from_public_obs(pub_obs_ver)
    payload = {
        'format': 'public_value_head_v3',
        'config': {'in_dim': int(head.in_dim), 'hidden_dim': int(head.hidden_dim)},
        'state_dict': {k: v.detach().cpu() for k, v in head.state_dict().items()},
        'actor_arch': meta.get('actor_arch'),
        'actor_file_sha256': meta.get('actor_file_sha256'),
        'actor_state_sha256': meta.get('actor_state_sha256'),
        'obs_version': obs_ver,
        'public_obs_version': pub_obs_ver,
        'leaf_scale': float(PUBLIC_VALUE_LEAF_SCALE),
        'score_definition': meta.get('score_definition', 'win=1.0, draw=0.5, loss=0.0; V_leaf=0.92*(2*sigmoid(logit)-1)'),
        'split_summary': meta.get('split_summary'),
        'train_config': meta.get('train_config'),
        'metrics': meta.get('metrics'),
    }
    if meta.get('platt_calibrator') is not None:
        payload['platt_calibrator'] = meta['platt_calibrator']
    if meta.get('outcome_mix_lambda') is not None:
        payload['outcome_mix_lambda'] = float(meta['outcome_mix_lambda'])
    torch.save(payload, str(out_p))
    return out_p


def load_public_value_head(
    path: str | Path,
    *,
    expected_actor: nn.Module | None = None,
    expected_actor_path: str | Path | None = None,
    expected_obs_version: str | None = PUBLIC_OBS_VERSION,
    device: str | torch.device = 'cpu',
) -> tuple[PublicValueHeadV3, dict[str, Any]]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f'公开价值头权重不存在: {p}')
    ckpt = torch.load(str(p), map_location=device, weights_only=False)
    if not isinstance(ckpt, dict) or ckpt.get('format') != 'public_value_head_v3':
        raise ValueError(f'无效的公开价值头格式: {p}')
    cfg = dict(ckpt.get('config') or {})
    in_dim = int(cfg.get('in_dim', 0))
    hidden_dim = int(cfg.get('hidden_dim', 128))
    if in_dim <= 0:
        raise ValueError(f'公开价值头 in_dim 非法: {in_dim}')

    if expected_obs_version is not None:
        exp_pub_ver = public_obs_version_for(expected_obs_version)
        if ckpt.get('public_obs_version') != exp_pub_ver:
            raise ValueError(
                f'公开特征版本不匹配: head={ckpt.get("public_obs_version")} expected={exp_pub_ver}'
            )

    if expected_actor is not None:
        exp_arch = getattr(expected_actor, 'arch', None)
        if exp_arch is not None and ckpt.get('actor_arch') is not None and ckpt.get('actor_arch') != exp_arch:
            raise ValueError(f'Actor 架构不匹配: head={ckpt.get("actor_arch")} actor={exp_arch}')
        exp_dim = int(getattr(expected_actor, 'hidden_dim', in_dim))
        if in_dim != exp_dim:
            raise ValueError(f'公开价值头输入维度不匹配: head={in_dim} actor.hidden_dim={exp_dim}')
        exp_state_sha = compute_actor_state_sha256(expected_actor)
        head_state_sha = ckpt.get('actor_state_sha256')
        if not head_state_sha or head_state_sha != exp_state_sha:
            raise ValueError(f'Actor 参数哈希不匹配: head={str(head_state_sha)[:16]} actor={exp_state_sha[:16]}')

    if expected_actor_path is not None:
        exp_file_sha = compute_file_sha256(expected_actor_path)
        head_file_sha = ckpt.get('actor_file_sha256')
        if head_file_sha and head_file_sha != exp_file_sha:
            raise ValueError(f'Actor 文件哈希不匹配: head={head_file_sha[:16]} actor={exp_file_sha[:16]}')

    obs_ver = ckpt.get('obs_version') or obs_version_from_public_obs(ckpt.get('public_obs_version', PUBLIC_OBS_VERSION))
    head = PublicValueHeadV3(in_dim=in_dim, hidden_dim=hidden_dim, obs_version=obs_ver).to(device)
    head.load_state_dict(ckpt['state_dict'], strict=True)
    head.eval()
    for param in head.parameters():
        param.requires_grad_(False)
    meta = {k: v for k, v in ckpt.items() if k != 'state_dict'}
    return head, meta
