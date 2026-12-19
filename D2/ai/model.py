"""非对称 Actor-Critic + GRU 时序记忆网络（Recurrent Masked PPO）。"""
import torch
import torch.nn as nn
from torch.distributions import Categorical

from ai.obs import ACTION_DIM, PRIVILEGED_OBS_DIM, PUBLIC_OBS_DIM


class MirrorRecurrentAC(nn.Module):
    """Actor 仅看实战迷雾 PublicObs + GRU 记忆；Critic 额外看 PrivilegedObs。"""

    def __init__(
        self,
        pub_dim: int = PUBLIC_OBS_DIM,
        priv_dim: int = PRIVILEGED_OBS_DIM,
        act_dim: int = ACTION_DIM,
        hidden_dim: int = 256,
    ):
        super().__init__()
        self.pub_dim = pub_dim
        self.priv_dim = priv_dim
        self.act_dim = act_dim
        self.hidden_dim = hidden_dim

        self.obs_encoder = nn.Sequential(
            nn.Linear(pub_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
        )
        self.gru = nn.GRU(hidden_dim, hidden_dim, batch_first=False)
        self.policy_head = nn.Sequential(
            nn.Linear(hidden_dim, 128),
            nn.SiLU(),
            nn.Linear(128, act_dim),
        )
        self.value_head = nn.Sequential(
            nn.Linear(hidden_dim + priv_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
            nn.Linear(hidden_dim, 128),
            nn.SiLU(),
            nn.Linear(128, 1),
        )

    def init_hidden(self, batch_size: int, device=None) -> torch.Tensor:
        return torch.zeros(1, batch_size, self.hidden_dim, device=device)

    @staticmethod
    def _mask_logits(logits: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        return logits.masked_fill(~mask, -1e9)

    @torch.no_grad()
    def act(
        self,
        obs: torch.Tensor,
        priv: torch.Tensor | None,
        mask: torch.Tensor,
        h: torch.Tensor,
        *,
        deterministic: bool = False,
    ):
        """单步推理：obs/mask 形状 (B, D)，h 形状 (1, B, H)。"""
        emb = self.obs_encoder(obs).unsqueeze(0)
        gru_out, next_h = self.gru(emb, h)
        feat = gru_out.squeeze(0)
        logits = self._mask_logits(self.policy_head(feat), mask)
        dist = Categorical(logits=logits)
        action = logits.argmax(dim=-1) if deterministic else dist.sample()
        log_prob = dist.log_prob(action)
        value = self.value_head(torch.cat([feat, priv], dim=-1)).squeeze(-1) if priv is not None else None
        return action, log_prob, value, next_h, dist.probs

    def evaluate_sequences(
        self,
        obs_seq: torch.Tensor,
        priv_seq: torch.Tensor,
        mask_seq: torch.Tensor,
        act_seq: torch.Tensor,
        done_seq: torch.Tensor,
        h0: torch.Tensor,
    ):
        """Chunked BPTT 批量评估：(T, B, ...)，按 done_seq 在 episode 边界清零 GRU 隐状态。"""
        T, B, _ = obs_seq.shape
        emb_seq = self.obs_encoder(obs_seq.reshape(T * B, -1)).reshape(T, B, self.hidden_dim)

        feats = []
        h = h0
        for t in range(T):
            out, h = self.gru(emb_seq[t : t + 1], h)
            feats.append(out.squeeze(0))
            if done_seq[t].any():
                # 仅对本步结束的 env 清零隐状态，防止跨局记忆污染
                keep = (~done_seq[t]).float().view(1, B, 1)
                h = h * keep

        feat_seq = torch.stack(feats, dim=0)
        logits_seq = self._mask_logits(self.policy_head(feat_seq), mask_seq)
        dist = Categorical(logits=logits_seq)
        log_probs = dist.log_prob(act_seq)
        entropy = dist.entropy()
        values = self.value_head(torch.cat([feat_seq, priv_seq], dim=-1)).squeeze(-1)
        return log_probs, entropy, values

    def export_actor_state(self, path: str):
        """只导出实战推理所需的 Actor 权重（不含 Critic value_head）。"""
        state = {
            k: v.cpu()
            for k, v in self.state_dict().items()
            if not k.startswith('value_head.')
        }
        torch.save(
            {
                'actor_state_dict': state,
                'pub_dim': self.pub_dim,
                'act_dim': self.act_dim,
                'hidden_dim': self.hidden_dim,
            },
            path,
        )
