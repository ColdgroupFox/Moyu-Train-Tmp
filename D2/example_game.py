"""可重放的六对六合成对局。python example_game.py [回放文件]"""
import json
import sys
from pathlib import Path
from game import Game, Pet, Skill


def demo(seed=42):
    teams = []
    for side,label in enumerate(('甲','乙')):
        row = []
        for i in range(6):
            row.append(Pet(label+str(i+1),180+i*5,100+i,
                (Skill('汲取',8,power=110,absorb=25),
                 Skill('冲击',8,priority=10,fixed=55,sure=True),
                 Skill('波纹',3,power=75,splash=12,magic=True),
                 Skill('护盾',2,shield=35)),hit=60+20*side,dodge=125))
        teams.append(row)
    g = Game(teams,seed=seed)
    while g.outcome is None:
        def choose(i):
            legal = g.legal(i)
            if g.turn==0:
                return ('s1','m2')[i]
            preferred = 'm2' if g.turn%5==0 else 'm0'
            return preferred if preferred in legal else legal[0]
        g.step(choose(0),choose(1))
    return g


if __name__=='__main__':
    if len(sys.argv)==1:
        print(json.dumps(demo().record(),ensure_ascii=False,indent=2))
    else:
        game = Game.replay(json.loads(Path(sys.argv[1]).read_text('utf-8-sig')))
        print('逐回合核验通过',game.turn,'回合，结果',game.outcome)
