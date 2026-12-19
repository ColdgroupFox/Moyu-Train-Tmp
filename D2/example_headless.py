"""用固定策略示范批量测试。没有 UI、浏览器或深度学习框架依赖。"""
from collections import Counter
from random import Random
from arena import Arena, defaults, ACTIONS


def trial(seed):
    cfg=defaults()
    cfg['seed']=seed
    env=Arena(cfg,keep=False)
    policy=Random(seed+10000)
    obs=env.observe()
    while obs['outcome'] is None:
        commands=[]
        for side in (0,1):
            legal=[cmd for cmd,flag in zip(ACTIONS,obs['mask'][side]) if flag]
            # 偏向技能，阵亡后可自行选择替补。可替换为推理函数。
            moves=[c for c in legal if c.startswith('m')]
            commands.append(policy.choice(moves or legal))
        obs=env.step(*commands)
    return obs['outcome'],obs['turn']


if __name__=='__main__':
    runs=[trial(seed) for seed in range(10)]
    print('outcomes',dict(Counter(x for x,_ in runs)))
    print('turns',sum(n for _,n in runs))
