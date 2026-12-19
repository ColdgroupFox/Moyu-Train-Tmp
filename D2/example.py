from audit import Subject,Fields,Slot,received,inspect_round,compare
from mechanics import Action
import json

def demo():
    a=Subject(500,300,('恶魔',),ticks={'中毒':0})
    b=Subject(480,480,shield=40,ticks={'烧伤':0},locked=True)
    f=Fields(Slot('血月',2),Slot('龙阵',1))
    first,reason=compare((Action(10,190),Action(9,220)),(a,b),f)
    events={('主动行动',0,None):[lambda:received(b,300,percent=80,block=30,cap=120)],
            ('主动行动',1,None):[lambda:received(a,100)]}
    trace,end=inspect_round([a,b],f,first,events)
    return dict(first=first,reason=reason,trace=trace,remaining=[end.weather.rounds,end.environment.rounds])
if __name__=='__main__':print(json.dumps(demo(),ensure_ascii=False,indent=2))

