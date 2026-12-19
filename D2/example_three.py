"""生成三费样例回放和离线演示页。"""
import json
from pathlib import Path
from ladder import LadderGame,load,PAN,TEA,INK,QUEEN,DRAGON,MECH

TEAMS=((PAN,TEA,INK),(DRAGON,QUEEN,MECH))
ROTATION={PAN:[0,1,2,3],TEA:[0,1,2,3],INK:[0,1,3,2],
          QUEEN:[0,2,1,3],DRAGON:[0,3,1,2],MECH:[0,1,2,3]}


def demo(seed=1):
    game=LadderGame([[load(n) for n in row] for row in TEAMS],seed=seed,limit=80)
    counts={}
    while game.outcome is None:
        commands=[]
        for i in (0,1):
            pet,_=game.info(i)
            seq=ROTATION[pet.name]
            index=counts.get(pet.name,0)
            legal=game.legal(i)
            planned={4:'s1',9:'s2'}.get(game.turn)
            if planned in legal:
                commands.append(planned)
                continue
            cmd=next(('m'+str(k) for k in seq[index:]+seq[:index] if 'm'+str(k) in legal),legal[0])
            if cmd.startswith('m'):counts[pet.name]=(index+1)%len(seq)
            commands.append(cmd)
        game.step(*commands)
    return game


if __name__=='__main__':
    g=demo()
    rec=g.record()
    assert LadderGame.replay(rec).observe()==g.observe()
    root=Path(__file__).resolve().parent
    data=json.dumps(rec,ensure_ascii=False,separators=(',',':'))
    (root/'results/three.json').write_text(data,'utf8')
    template=root/'three_template.html'
    if template.exists():
        (root/'results/three.html').write_text(template.read_text('utf8').replace('/*RECORD*/',data.replace('<',r'\u003c')),'utf8')
    print(g.turn,g.outcome)
    for t in rec['turns']:
        print(t['state']['turn'],' '.join(e['detail']['skill'] for e in t['events'] if e['event']=='效果'),
              [e['event'] for e in t['events'] if e['event'] in ('自动补位','驱逐结算')])

