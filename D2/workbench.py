"""Windows launcher and loopback-only transport for the test bench."""
import json
import os
import re
from pathlib import Path
import sys
import subprocess
import secrets
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from time import monotonic
from threading import Lock
from affinity import resistance_table
from rules28 import WEATHER,ENV,critical_percent
from special_core import worksheet as special_worksheet
from protection_core import worksheet as protection_worksheet
from field_core import worksheet as field_worksheet
from configuration import validate_rules
from timing import PATTERNS
from catalog215 import SAMPLES
from status_core import worksheet as status_worksheet
from stage_core import worksheet as stage_worksheet
from pp_core import worksheet as pp_worksheet
from hp_core import worksheet
from damage_core import preview as damage_preview
from arena import migrate_panel_config,Arena,PETS,TALENTS,build,compile_pet,defaults,NATURE,BONDS,TYPES,STATS,VERSION,require,GEAR_SLOTS
import pets
from ai.inference import DEFAULT_ACTOR_PATH, PurePythonActor
from ai.obs import ACTIONS, extract_public_obs, legal_mask, summarize_turn_events, zero_delta
from ai.team_import import build_mirror_16_arena_builds, import_moyu_replay_bytes

def mirror_16_arena_config(seed=42):
    cfg=defaults()
    cfg['seed']=seed
    cfg['limit']=100
    team=build_mirror_16_arena_builds()
    cfg['teams']=[team,[dict(x) for x in team]]
    return cfg

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'RocoLab'
STATIC={'':'index.html','app.js':'app.js','style.css':'style.css','lab.svg':'lab.svg','advanced.js':'advanced.js','sprites.js':'sprites.js'}
ASSET_RE=re.compile(r'^assets/(pets|talents|status|prop|marks)/[A-Za-z0-9_-]+\.png$')


class Workbench:
    def __init__(self,path):
        self.path=path
        self.warning=''
        self.arena=Arena()
        self.actor=None
        self.ai_error=''
        self.ai_enabled=False
        self.ai_deterministic=False
        self.ai_last_probs=[]
        self.ai_last_move=''
        if DEFAULT_ACTOR_PATH.is_file():
            try:self.actor=PurePythonActor.from_file(DEFAULT_ACTOR_PATH)
            except Exception as exc:self.ai_error=str(exc)
        else:
            self.ai_error='未找到 actor_latest.pt'
        self._reset_ai_history()
        if path.exists():
            try:
                self.arena=Arena.replay(json.loads(path.read_text('utf8')))
                self._reset_ai_history()
            except Exception:self.warning='旧存档未能恢复，已打开默认阵容。'

    def _reset_ai_history(self):
        h0=self.actor.init_hidden() if self.actor is not None else []
        g=self.arena.game
        rev={g.battle.teams[0].active} if g is not None else {0}
        self.ai_history=[{'h':list(h0),'revealed':set(rev),'last_delta':zero_delta()}]
        self.ai_last_probs=[]
        self.ai_last_move=''

    def _ai_state(self):
        return {
            'available':self.actor is not None,
            'enabled':self.ai_enabled and self.actor is not None,
            'deterministic':self.ai_deterministic,
            'path':str(DEFAULT_ACTOR_PATH),
            'error':self.ai_error,
            'lastMove':self.ai_last_move,
            'lastProbs':self.ai_last_probs,
        }

    def _ai_pick_and_step(self,left):
        g=self.arena.game
        cur_idx=min(self.arena.cursor,len(self.ai_history)-1)
        st=self.ai_history[cur_idx]
        obs=extract_public_obs(g,1,st['last_delta'],st['revealed'])
        leg=self.arena.legal(1)
        mask=legal_mask(leg)
        act_idx,next_h,probs=self.actor.act(obs,mask,st['h'],deterministic=self.ai_deterministic)
        right=ACTIONS[act_idx]
        if right not in leg:
            right=leg[0]
        top3=sorted(((ACTIONS[i],round(probs[i],4)) for i in range(len(probs)) if mask[i]),key=lambda x:-x[1])[:3]
        self.ai_last_probs=[{'cmd':c,'prob':p} for c,p in top3]
        self.ai_last_move=right

        hp_b=(g.battle.teams[0].front.hp,g.battle.teams[1].front.hp)
        max_hp=(g.battle.teams[0].front.maximum,g.battle.teams[1].front.maximum)
        sh_b=(g.battle.teams[0].front.shield,g.battle.teams[1].front.shield)
        w_b=g.fields.weather.active
        e_b=g.fields.environment.active

        self.arena.step(left,right)

        g2=self.arena.game
        step_events=self.arena.steps[self.arena.cursor-1]['events'] if self.arena.cursor>0 else []
        hp_a=(g2.battle.teams[0].front.hp,g2.battle.teams[1].front.hp)
        sh_a=(g2.battle.teams[0].front.shield,g2.battle.teams[1].front.shield)
        _,delta1=summarize_turn_events(
            step_events,(left,right),hp_b,max_hp,hp_a,sh_b,sh_a,
            g2.fields.weather.active!=w_b,g2.fields.environment.active!=e_b,
        )
        new_rev=set(st['revealed'])
        new_rev.add(g2.battle.teams[0].active)
        del self.ai_history[self.arena.cursor:]
        self.ai_history.append({'h':next_h,'revealed':new_rev,'last_delta':delta1})

    def call(self,op,d):
        if op=='migrate-panel':return migrate_panel_config(d)
        if op=='validate':return Arena(d).config
        if op=='preview':return compile_pet(d)[1]
        if op=='panel':
            pet,report=compile_pet(d['pet'])
            rules,board=validate_rules(d['rules'])
            if 'specialSheet' in d:
                try:report['special']=special_worksheet(pet,d['pet']['initial'],d['specialSheet'])
                except (TypeError,ValueError) as err:report['specialError']='请检查技能和初始 PP。'+str(err)
            if 'guardSheet' in d:
                try:report['guardRows']=protection_worksheet(pet,d['pet']['initial'],d['guardSheet'])
                except (ValueError,TypeError,KeyError) as err:
                    report['guardError']='请检查防护参数、开局精力和 PP。'+str(err)
            if 'fieldSheet' in d:
                try:report['fieldRows']=field_worksheet(board,d['fieldSheet'])
                except ValueError:report['fieldError']='请检查场地回合数和调整量，必须为整数且绝对值不超过 999。'
            report['resistances']=resistance_table(pet.types)
            try:report['statusRows']=status_worksheet(pet,d['pet']['initial'],rules['wake'])
            except ValueError as err:report['statusError']=str(err) or '请检查初始异常的结算次数'
            if 'stageSheet' in d:
                sheet=d['stageSheet']
                try:report['stageRows']=stage_worksheet(d['pet']['initial'],sheet['locks'],sheet['amount'])
                except ValueError:report['stageError']='请检查初始强化配置，升降级数须为 1 至 6。'
            if 'ppSheet' in d:
                try:report['ppRows']=pp_worksheet(pet,d['pet']['initial'],d['ppSheet'])
                except ValueError as err:
                    report['ppError']=str(err) if str(err).startswith('第 ') else '请检查定额和比例，比例须为 0 至 100 的整数。'
            if 'worksheet' in d:
                try:report['hpRows']=worksheet(report['values'][0],d['worksheet'])
                except ValueError:report['hpError']='请检查试算输入，起始精力须在 0 至 '+str(report['values'][0])+' 之间，回复上限为 0–100%。'
            grade=d['pet']['initial']['critical']
            def percent(resistance):
                return float(critical_percent(rules['crit'],grade,attack=pet.gear_crit,
                    resistance=resistance,step=rules['crit_step'],grades=rules['crit_grades']))
            report['crit_zero']=percent(0)
            try:foe=compile_pet(d['foe'])[0]
            except (ValueError,TypeError,KeyError):return report
            report['damage']=damage_preview(pet,foe,rules)
            report.update(foe_resist=foe.gear_anti_crit,crit_vs=percent(foe.gear_anti_crit))
            return report
        if op=='turn-preview':return self.arena.preview(*d)
        if op=='export':return self.arena.record()
        if op=='init':
            from contextlib import closing
            import sqlite3
            from ladder import DB, TYPES
            pools={}
            with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as con:
                con.row_factory=sqlite3.Row
                for n,p in PETS.items():
                    plugin=pets.get_plugin(n)
                    allowed=plugin.allowed_skills() if plugin is not None else {s.sid for s in p.skills}
                    rows=con.execute('SELECT skill_id,skill,kind,damage_type,power,pp_max,priority FROM skills WHERE pet_id=?',(p.pid,)).fetchall()
                    by_id={r['skill_id']:r for r in rows}
                    for sid in allowed:
                        if sid not in by_id and p.source=='replay_p13_metadata.json':
                            from ladder import load as load_skill_pet
                            tech=load_skill_pet(n,skills=(sid,),con=con).skills[0]
                            by_id[sid]=dict(skill=tech.name,kind=tech.element+'系',damage_type={'物理':1,'魔法':2}.get(tech.category,3),
                                            power=tech.power,pp_max=tech.pp,priority=tech.priority)
                        elif sid not in by_id and sid in plugin.supplemental_skills:
                            meta=plugin.extra_skill_meta.get(sid) or con.execute(
                                'SELECT skill_id,skill,kind,damage_type,power,pp_max,priority FROM skills WHERE skill_id=? LIMIT 1',(sid,)).fetchone()
                            if meta:
                                by_id[sid]=meta
                    ordered=[s.sid for s in p.skills]+[sid for sid in sorted(allowed) if sid not in {s.sid for s in p.skills}]
                    pools[n]=[dict(sid=sid,name=by_id[sid]['skill'],element=by_id[sid]['kind'].split('系')[0],
                                   category={1:'物理',2:'魔法'}.get(by_id[sid]['damage_type'],'变化'),
                                   power=by_id[sid]['power'] or 0,pp=by_id[sid]['pp_max'],priority=by_id[sid]['priority'])
                              for sid in ordered if sid in by_id]
            return dict(version=VERSION,examples=SAMPLES,gearSlots=GEAR_SLOTS,patterns=list(PATTERNS),fields=WEATHER+ENV+['锁定'],stats=STATS,nature=NATURE,bonds=BONDS,types=TYPES,
                        builds={n:build(n) for n in PETS},defaults=defaults(),warning=self.warning,
                        presets={n:dict(talent=p.talent,talents=[dict(id=tid,name=tname) for tname,tid in TALENTS.get(n,[])],cost=p.cost,pool=pools.get(n,[]),settings=[dict(
                            target='对方' if s.targets_enemy else '自身',pending=s.attack_type==1 and s.targets_enemy,
                            sure=s.sure,repeats=s.repeats,category=s.category,magic=s.magic,power=s.power) for s in p.skills],moves=[s.name for s in p.skills]) for n,p in PETS.items()},
                        pets={n:dict(pid=p.pid,talent_id=p.talent_id,talents=[dict(id=tid,name=tname) for tname,tid in TALENTS.get(n,[])],cost=p.cost,types=list(p.types),talent=p.talent,crest=pets.all_crests().get(n)) for n,p in PETS.items()},
                        tips=pets.all_skill_tips(),
                        ai=self._ai_state(),
                        current=self.arena.snapshot())
        if op=='ai-mirror-start':
            require(self.actor is not None,self.ai_error or '未加载 AI 权重')
            self.arena=Arena(mirror_16_arena_config())
            self.ai_enabled=True
            self._reset_ai_history()
        elif op=='ai-toggle':
            if isinstance(d,dict):
                if 'enabled' in d:self.ai_enabled=bool(d['enabled']) and self.actor is not None
                if 'deterministic' in d:self.ai_deterministic=bool(d['deterministic'])
            return self._ai_state()
        elif op=='step':
            if len(d)==2 and (d[1]=='__ai__' or (self.ai_enabled and self.actor is not None and not d[1])):
                require(self.actor is not None,self.ai_error or '未加载 AI 权重')
                self._ai_pick_and_step(d[0])
            else:
                self.arena.step(*d)
                self._reset_ai_history()
        elif op=='seek':
            self.arena.seek(d)
        elif op=='start':
            self.arena=Arena(d)
            self._reset_ai_history()
        elif op=='import-moyu-team':
            import base64
            raw_bytes=base64.b64decode(d['data_b64'])
            builds,summary=import_moyu_replay_bytes(raw_bytes,d.get('filename',''))
            cfg=dict(self.arena.config)
            cfg['teams']=list(cfg['teams'])
            side=d.get('side',0)
            if side=='both':
                cfg['teams']=[builds,[dict(x) for x in builds]]
            else:
                idx=1 if int(side)==1 else 0
                cfg['teams'][idx]=builds
            self.arena=Arena(cfg)
            self._reset_ai_history()
            return dict(**self.arena.snapshot(),warning=self.warning,ai=self._ai_state(),imported=summary)
        elif op=='load':
            self.arena=Arena.replay(d)
            self._reset_ai_history()
        else:raise ValueError('未知操作')
        self.warning=''
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_suffix('.'+secrets.token_hex(5)+'.tmp')
            tmp.write_text(json.dumps(self.arena.record(),ensure_ascii=False),'utf8')
            tmp.replace(self.path)
        except OSError:
            self.warning='未能自动保存，请导出存档。'
        return dict(**self.arena.snapshot(),warning=self.warning,ai=self._ai_state())


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def valid(self):
        return (self.headers.get('Host')==self.server.host and
                self.path.startswith(self.server.prefix))

    def send(self,data,mime='application/json',status=200):
        if not isinstance(data,bytes):
            data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        ctype = mime if mime.startswith('image/') else mime + '; charset=utf-8'
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        name=self.path[len(self.server.prefix):]
        if not self.valid():return self.send_error(404)
        if name in STATIC:
            p=ROOT/'ui'/STATIC[name]
            return self.send(p.read_bytes(),{'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml'}[p.suffix])
        if ASSET_RE.match(name):
            p=ROOT/'ui'/name
            if p.is_file():return self.send(p.read_bytes(),'image/png')
        return self.send_error(404)

    def do_POST(self):
        if (not self.valid() or self.headers.get('Origin')!='http://'+self.server.host or
                self.headers.get('Content-Type')!='application/json'):return self.send_error(403)
        op=self.path[len(self.server.prefix):]
        self.server.last=monotonic()
        if op=='ping':return self.send(True)
        if op=='test-close' and self.server.testing:
            self.send(True)
            self.server.last=-1000
            return
        try:
            size=int(self.headers.get('Content-Length',0))
            require(0<size<=15_000_000,'文件过大或为空')
            data=json.loads(self.rfile.read(size))
            with self.server.guard:result=self.server.work.call(op,data)
        except (ValueError,TypeError,IndexError,KeyError,AttributeError,RecursionError,OverflowError) as exc:
            msg=str(exc) if isinstance(exc,ValueError) and not isinstance(exc,json.JSONDecodeError) else '请检查阵容字段或导入的存档格式'
            return self.send({'error':msg},status=400)
        except Exception as exc:
            return self.send({'error':f'结算失败 · {exc}'},status=500)
        self.send(result)


def server(path):
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    srv.host='127.0.0.1:'+str(srv.server_port)
    srv.prefix='/'+secrets.token_urlsafe(24)+'/'
    srv.url='http://'+srv.host+srv.prefix
    srv.work=Workbench(path)
    srv.guard=Lock()
    srv.testing=False
    srv.last=monotonic()
    srv.timeout=2
    return srv


def launch(url):
    for folder in ('PROGRAMFILES(X86)','PROGRAMFILES','LOCALAPPDATA'):
        for exe in ('Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe'):
            path=Path(os.environ.get(folder,''))/exe
            if path.is_file():
                subprocess.Popen([str(path),'--app='+url,'--window-size=1400,960','--no-first-run'])
                return
    import webbrowser
    webbrowser.open(url)


def main():
    test='--test-server' in sys.argv
    directory=Path.cwd() if test else DATA
    with server(directory/'last-match-D2.26.json') as srv:
        if test:
            srv.testing=True
            (directory/'test-address.txt').write_text(srv.url,'utf8')
        else:launch(srv.url)
        while monotonic()-srv.last<150:
            srv.handle_request()


if __name__=='__main__':
    try:main()
    except Exception as exc:
        if not getattr(sys,'frozen',False):raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,str(exc),'RocoLab 启动失败',16)
