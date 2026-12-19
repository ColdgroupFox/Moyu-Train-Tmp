"""零 PyTorch/NumPy 依赖的纯 Python Actor 推理引擎（支持直接加载 .pt 权重）。"""
from array import array
from collections import OrderedDict
import math
import operator
from pathlib import Path
import pickle
import random
import zipfile

DEFAULT_ACTOR_PATH = Path(__file__).resolve().parent / 'actor_latest.pt'


class _Storage:
    def __init__(self, data: list[float]):
        self.data = data


class _TorchUnpickler(pickle.Unpickler):
    def __init__(self, file, zf: zipfile.ZipFile, prefix: str):
        super().__init__(file)
        self.zf = zf
        self.prefix = prefix
        self._storages: dict[str, _Storage] = {}

    def persistent_load(self, pid):
        # PyTorch zip format: ('storage', storage_type, key, location, numel)
        if isinstance(pid, tuple) and len(pid) >= 3 and pid[0] == 'storage':
            key = str(pid[2])
            if key not in self._storages:
                raw = self.zf.read(f'{self.prefix}data/{key}')
                arr = array('f')
                arr.frombytes(raw)
                self._storages[key] = _Storage(list(arr))
            return self._storages[key]
        return None

    def find_class(self, module, name):
        if module == 'collections' and name == 'OrderedDict':
            return OrderedDict
        if module == 'torch._utils' and name == '_rebuild_tensor_v2':
            return _rebuild_tensor_v2
        if module == 'torch' and name in ('FloatStorage', 'HalfStorage', 'BFloat16Storage', 'IntStorage', 'LongStorage'):
            return object
        return super().find_class(module, name)


def _rebuild_tensor_v2(storage: _Storage, storage_offset: int, size: tuple[int, ...], stride: tuple[int, ...], requires_grad=False, backward_hooks=None):
    numel = 1
    for d in size:
        numel *= d
    flat = storage.data[storage_offset : storage_offset + numel]
    if len(size) == 0:
        return flat[0] if flat else 0.0
    if len(size) == 1:
        return flat
    if len(size) == 2:
        rows, cols = size
        return [flat[r * cols : (r + 1) * cols] for r in range(rows)]
    raise ValueError(f'Unsupported tensor rank: {size}')


def load_actor_weights(pt_path: Path | str) -> dict:
    """加载 actor_latest.pt（优先用标准库纯 Python 解析，不依赖 torch/numpy）。"""
    path = Path(pt_path)
    with zipfile.ZipFile(path, 'r') as zf:
        names = zf.namelist()
        pkl_name = next((n for n in names if n.endswith('data.pkl')), None)
        if pkl_name is None:
            raise ValueError(f'无效的 PyTorch 权重包: {path}')
        prefix = pkl_name[: -len('data.pkl')]
        with zf.open(pkl_name) as fh:
            ckpt = _TorchUnpickler(fh, zf, prefix).load()
    if not isinstance(ckpt, dict) or 'actor_state_dict' not in ckpt:
        raise ValueError(f'权重文件缺少 actor_state_dict: {path}')
    return ckpt


def _silu(x: float) -> float:
    if x < -60.0:
        return 0.0
    return x / (1.0 + math.exp(-x))


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _tanh(x: float) -> float:
    return math.tanh(x)


def _layer_norm(vec: list[float], weight: list[float], bias: list[float], eps: float = 1e-5) -> list[float]:
    n = len(vec)
    mean = sum(vec) / n
    var = sum((x - mean) * (x - mean) for x in vec) / n
    inv_std = 1.0 / math.sqrt(var + eps)
    return [((x - mean) * inv_std) * w + b for x, w, b in zip(vec, weight, bias)]


def _linear(vec: list[float], weight: list[list[float]], bias: list[float], *, sparse: bool = False) -> list[float]:
    mul = operator.mul
    if sparse:
        nz = [(idx, val) for idx, val in enumerate(vec) if val != 0.0]
        return [b + sum(row[idx] * val for idx, val in nz) for row, b in zip(weight, bias)]
    return [b + sum(map(mul, row, vec)) for row, b in zip(weight, bias)]


class PurePythonActor:
    """严格复现 MirrorRecurrentAC Actor 前向推理（零外部依赖）。"""

    def __init__(self, ckpt: dict):
        sd = ckpt['actor_state_dict']
        self.pub_dim = int(ckpt.get('pub_dim', 982))
        self.act_dim = int(ckpt.get('act_dim', 11))
        self.hidden_dim = int(ckpt.get('hidden_dim', 256))

        self.enc_w0 = sd['obs_encoder.0.weight']
        self.enc_b0 = sd['obs_encoder.0.bias']
        self.enc_ln0_w = sd['obs_encoder.1.weight']
        self.enc_ln0_b = sd['obs_encoder.1.bias']
        self.enc_w1 = sd['obs_encoder.3.weight']
        self.enc_b1 = sd['obs_encoder.3.bias']
        self.enc_ln1_w = sd['obs_encoder.4.weight']
        self.enc_ln1_b = sd['obs_encoder.4.bias']

        self.gru_ih_w = sd['gru.weight_ih_l0']
        self.gru_hh_w = sd['gru.weight_hh_l0']
        self.gru_ih_b = sd['gru.bias_ih_l0']
        self.gru_hh_b = sd['gru.bias_hh_l0']

        self.pol_w0 = sd['policy_head.0.weight']
        self.pol_b0 = sd['policy_head.0.bias']
        self.pol_w1 = sd['policy_head.2.weight']
        self.pol_b1 = sd['policy_head.2.bias']

    @classmethod
    def from_file(cls, pt_path: Path | str = DEFAULT_ACTOR_PATH) -> 'PurePythonActor':
        return cls(load_actor_weights(pt_path))

    def init_hidden(self) -> list[float]:
        return [0.0] * self.hidden_dim

    def act(
        self,
        obs: list[float],
        mask: list[bool],
        h: list[float],
        *,
        deterministic: bool = False,
        rng: random.Random | None = None,
    ) -> tuple[int, list[float], list[float]]:
        # 1. obs_encoder
        x = _linear(obs, self.enc_w0, self.enc_b0, sparse=True)
        x = _layer_norm(x, self.enc_ln0_w, self.enc_ln0_b)
        x = [_silu(v) for v in x]
        x = _linear(x, self.enc_w1, self.enc_b1)
        x = _layer_norm(x, self.enc_ln1_w, self.enc_ln1_b)
        x = [_silu(v) for v in x]

        # 2. GRUCell (PyTorch gate order: r, z, n)
        H = self.hidden_dim
        gi = _linear(x, self.gru_ih_w, self.gru_ih_b)
        gh = _linear(h, self.gru_hh_w, self.gru_hh_b)
        next_h = [0.0] * H
        for i in range(H):
            r = _sigmoid(gi[i] + gh[i])
            z = _sigmoid(gi[H + i] + gh[H + i])
            n = _tanh(gi[2 * H + i] + r * gh[2 * H + i])
            next_h[i] = (1.0 - z) * n + z * h[i]

        # 3. policy_head + masked softmax
        p = _linear(next_h, self.pol_w0, self.pol_b0)
        p = [_silu(v) for v in p]
        logits = _linear(p, self.pol_w1, self.pol_b1)

        masked = [v if ok else -1e9 for v, ok in zip(logits, mask)]
        max_l = max(masked)
        exps = [math.exp(v - max_l) if ok else 0.0 for v, ok in zip(masked, mask)]
        total = sum(exps)
        if total <= 0.0:
            valid = [i for i, ok in enumerate(mask) if ok]
            probs = [1.0 / len(valid) if ok else 0.0 for ok in mask]
        else:
            probs = [e / total for e in exps]

        if deterministic:
            act_idx = max((i for i, ok in enumerate(mask) if ok), key=lambda i: probs[i])
        else:
            r_val = (rng or random).random()
            cum = 0.0
            act_idx = next((i for i, ok in enumerate(mask) if ok), 0)
            for i, pr in enumerate(probs):
                if not mask[i]:
                    continue
                cum += pr
                if r_val <= cum:
                    act_idx = i
                    break
        return act_idx, next_h, probs
