"""Parse local copies of the QQ skills tab only. Never write to the simulator."""
import csv, json, re
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUT = BASE / 'results/roco'
RAW = OUT / 'raw'
DB = BASE.parent / 'output'
def readcsv(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def save(path,text):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(text,encoding='utf8')
    tmp.replace(path)

def data(path,obj):
    save(path,json.dumps(obj,ensure_ascii=False,indent=2))

def sections(text):
    rows = [re.sub('[\ue000-\uf8ff\ufffc\u200b]','',l).strip() for l in text.splitlines()]
    rows = [l for l in rows if l]
    group = None
    cuts = []
    for i,l in enumerate(rows):
        if l=='调整' and i:
            cuts.append((i-1,group))
        if l in ('技能','血脉','异常','天气','环境','场地','状态','印记','特殊效果','特性'):
            group=l
    for j,(i,k) in enumerate(cuts):
        end=cuts[j+1][0] if j+1<len(cuts) else len(rows)
        body=rows[i+2:end]
        meta={}
        if len(body)>=4 and body[1].startswith('威力') and body[2].startswith('PP') and body[3].startswith('速度'):
            k='技能'
            meta=dict(zip(('分类','威力','PP','速度'),[body[0],body[1][2:],body[2][2:],body[3][2:]]))
            body=body[4:]
        elif k!='血脉':
            continue
        note=[]
        for m,line in enumerate(body):
            if line.startswith(('转自','复制来源','觉醒所需材料','展开补充描述','召唤技能','施加技能')) or line in ('技能','异常','天气','环境','场地','血脉'):
                note=body[m:]
                body=body[:m]
                break
        origin=next((v for v in note if v.startswith('转自')),'')
        date=next((v for v in note if re.fullmatch(r'(\d+年)?\d+月\d+日',v)),'')
        yield dict(类型=k,名称=rows[i],**meta,正文='\n'.join(v for v in body if v!='收起补充描述'),来源=origin,日期=date,有折叠提示=any('展开补充描述' in v for v in note))

def main():
    targets=readcsv(DB/'pets.csv') + readcsv(BASE/'extras.csv')
    skills=readcsv(DB/'skills.csv')
    talents=readcsv(DB/'talents.csv')
    result=[]
    gaps=[]
    index=['# Roco攻略 · 技能测试','', '来源为 QQ 小程序的页面解析。资料可能与当前版本不同，未写入模拟器。','']
    folder=OUT/'pets'
    folder.mkdir(parents=True,exist_ok=True)
    for pet in targets:
        pid,name=pet['pet_id'],pet['pet']
        src=RAW/(pid+'.txt')
        if not src.exists():
            gaps.append([pid,name,'缺页',''])
            continue
        names=RAW/(pid+'.names')
        listed=names.read_text(encoding='utf-8-sig').splitlines() if names.exists() else []
        listed=[s.strip() for s in listed if s.strip() and not s.startswith('[')]
        expect={r['bloodline'] for r in talents if r['pet']==name}
        known={r['skill']:r['skill_id'] for r in skills if r['pet_id']==pid}
        entries={}
        first=src.read_text(encoding='utf-8-sig')
        header=re.search(r'\n血脉\n(.*?)\n. 调整',first,re.S)
        if header:
            expect.update(re.findall(r'(?m)^[\w·]+$',header[1]))
        for path in [src,*sorted(RAW.glob(pid+'_*.txt'))]:
            for row in sections(path.read_text(encoding='utf-8-sig')):
                key=row['类型'],row['名称']
                if key in entries:
                    if entries[key]['正文']!=row['正文']:
                        gaps.append([pid,name,'多版本见原文',key[1]])
                    continue
                row['文件']=path.name
                if row['类型']=='技能':
                    row['技能ID']=known.get(key[1]) or None
                entries[key]=row
                if not row['正文'] or row['有折叠提示']:
                    gaps.append([pid,name,'缺正文或有折叠',key[1]])
        for sk in known:
            if ('技能',sk) not in entries:
                gaps.append([pid,name,'数据库技能未匹配',sk])
        for k,expected in [('技能',listed),('血脉',expect)]:
            for title in sorted(set(expected)):
                if (k,title) not in entries:
                    gaps.append([pid,name,'页面未匹配'+k,title])
        sc=sum(k=='技能' for k,t in entries)
        if not sc or not listed:
            gaps.append([pid,name,'缺技能或目录',''])
        record=dict(编号=pid,宠物=name,页面技能目录=listed,条目=list(entries.values()))
        result.append(record)
        md=[f'# {name}（{pid}）','', 'QQ「Roco攻略」· 技能测试。保留页面用词及公式。']
        for row in sorted(entries.values(),key=lambda r:r['类型']=='技能'):
            md+=['',f"## {row['类型']} · {row['名称']}",'']
            if '分类' in row:
                md += [f"{row['分类']}　威力 {row['威力']}　PP {row['PP']}　速度 {row['速度']}",'']
            md += [row['正文'].replace('\n','\n\n').replace('*','\\*'),'',row['来源']+' '+row['日期'],'',f"[页面原文](../raw/{row['文件']})"]
        save(folder/f'{pid}.md','\n'.join(md))
        index.append(f'- [{pid} {name}](pets/{pid}.md)　技能 {sc}　血脉 {len(entries)-sc}')
    stats=Counter(t['类型'] for r in result for t in r['条目'])
    print(len(result),stats,Counter(i[2]for i in gaps))
    data(OUT/'all.json',result)
    database=[]
    for p in skills:
        matches=[(r,s) for r in result for s in r['条目']
                 if s['类型']=='技能' and s['名称']==p['skill'] and s.get('技能ID')==p['skill_id'] and s['正文']]
        direct=[m for m in matches if m[0]['编号']==p['pet_id']]
        if not direct:
            matches=[(r,s) for r,s in matches if s['PP']==p['pp_max'] and s['速度']==p['priority'] and s['分类']==p['kind']]
            if len({s['正文'] for r,s in matches})!=1:
                matches=[]
        ref=(direct or matches)
        database.append(dict(宠物=p['pet'],编号=p['pet_id'],名称=p['skill'],技能ID=p['skill_id'],
            匹配='本宠' if direct else '同技能引用' if ref else '缺详细解析',
            原页宠物=ref[0][0]['宠物'] if ref else None,解析=ref[0][1] if ref else None))
    data(OUT/'数据库配招.json',database)
    print(Counter(d['匹配']for d in database))
    data(OUT/'review.json',gaps)
    pairs={(r['编号'],s['名称']) for r in result for s in r['条目'] if s['类型']=='技能' and s['正文']}
    blood={(r['宠物'],s['名称']) for r in result for s in r['条目'] if s['类型']=='血脉' and s['正文']}
    checked={r['编号'] for r in result}
    dbs=[(p['pet_id'],p['skill']) for p in skills if p['pet_id'] in checked]
    dbb=[(p['pet'],p['bloodline']) for p in talents if any(p['pet']==r['宠物'] for r in result)]
    print('数据库配招及血脉',sum(k in pairs for k in dbs),len(dbs),sum(k in blood for k in dbb),len(dbb))
    data(OUT/'coverage.json',dict(目标=len(targets),已读=len(result),配招总数=len(skills),血脉总数=len(talents),
           配招未对齐=[k for k in dbs if k not in pairs],血脉未对齐=[k for k in dbb if k not in blood],
           页面记录=dict(stats),技能名称数=len(set(k[1] for k in pairs)),血脉名称数=len(set(k[1] for k in blood))))
    index.insert(3,f"\n已保存 {len(result)}/{len(targets)} 只，技能 {stats['技能']} 条，血脉 {stats['血脉']} 条。按宠物计数，共用技能会重复。见[待核项](review.json)。\n")
    save(OUT/'目录.md','\n'.join(index))
if __name__=='__main__':
    main()
