"""四回合合成复算，使用固定随机种子。"""
import json
from random import Random
from audit import Fields, Subject, received
from mechanics import Action
from lifecycle import Battle, Team, Healing, drain


def demo():
    rng = Random(7)
    b = Battle((Team([Subject(200,100)]),
                Team([Subject(200,200,shield=60),Subject(120,120)])))
    b.healing[0] = Healing(50)
    fields = Fields()
    actions = (Action(12,100),Action(9,90))
    trace = []

    def strike(x):
        a,d = x.teams
        damage = received(d.front,80)
        gain = drain(a.front,damage['output'],healing=x.healing[0])
        x.confined[1] = 2
        return dict(damage=damage,gain=gain,confine=2)

    def reply(x):
        return x.teams[0].front.lose(10)

    for turn in range(1,5):
        effects = {(1,0,'效果'):reply}
        if turn==1:
            effects[0,0,'效果'] = strike
        if turn==4:
            effects[0,0,'效果'] = lambda x:x.expel(0,1)
        b,fields,log = b.play(actions,fields,rng=rng,effects=effects)
        trace.append(dict(turn=turn,active=[t.active for t in b.teams],
                          hp=[[p.hp for p in t.members] for t in b.teams],log=log))
    return trace


if __name__=='__main__':
    print(json.dumps(demo(),ensure_ascii=False,indent=2))
