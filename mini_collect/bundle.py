"""Combine separately sourced skill records, preserving page origin and unresolved items."""
from export import *
import zipfile
def load(s):
    return json.loads((OUT/s).read_text('utf8'))

def separate(path):
    raw=path.read_text('utf8')
    name=path.stem
    cleaned=[re.sub('[\ue000-\uf8ff\ufffc\u200b]','',l).strip() for l in raw.splitlines()]
    lines=[l for l in cleaned if l]
    if lines[0]!='技能资料' or lines[3]!=name:raise ValueError(path)
    sub='收起该技能的其他测试投稿'
    start=lines.index(sub)+1 if sub in lines else 3
    if lines[start]!=name:return
    parts=[l for l in lines[start+1:] if l!='调整']
    if not parts[3].startswith('速度'):return
    text=[]
    source=''
    for line in parts[4:]:
        if line.startswith('转自'):
            source=line
            break
        if line.startswith(('加载中','若发现当前','可对对手','暂无测试','复制来源','展开补充描述','拥有 「')):break
        text.append(line)
    if not text or path.suffix=='.brief':return
    return dict(名称=name,类型='技能',分类=parts[0],威力=parts[1][2:],PP=parts[2][2:],速度=parts[3][2:],
                正文='\n'.join(text),来源=source,文件='independent/'+path.name,栏目='其他测试投稿' if sub in lines else '技能详情')

def bundle():
    allpets=load('all.json')
    reviews=load('review.json')
    table=load('数据库配招.json')
    details={}
    search=OUT/'independent'
    for path in search.glob('*.txt'):
        entry=separate(path)
        if entry:details[path.stem]=entry
    data(OUT/'独立技能.json',details)
    refs=readcsv(DB/'skills.csv')
    for entry,ref in zip(table,refs,strict=True):
        if entry['解析']:continue
        hit=details.get(entry['名称'])
        if hit and (hit['分类'],hit['PP'],hit['速度'])==(ref['kind'],ref['pp_max'],ref['priority']):
            entry.update(匹配=hit['栏目'],解析=hit)
    data(OUT/'数据库配招.json',table)
    summary=load('coverage.json')
    summary['本宠页缺少的配招']=summary.pop('配招未对齐')
    summary['最终未对齐']=[r['名称'] for r in table if not r['解析']]
    summary['配招来源']=dict(Counter(d['匹配']for d in table))
    supplement=[]
    for pid,pet,what,name in reviews:
        if what not in ('页面未匹配技能','数据库技能未匹配'):continue
        status='未找到精确结果'
        if name in details:
            status=details[name]['栏目']
            if details[name]['正文'] in ('必中','非必中'):
                status='仅命中标签'
                labels=set((search/(name+'.txt')).read_text('utf8').splitlines())
                if {'必中','非必中'}<=labels:status='仅命中标签且投稿冲突'
        elif (search/(name+'.txt')).exists():status='投稿无可提取正文'
        elif (search/(name+'.brief')).exists():status='仅基础描述'
        supplement.append([pid,pet,name,status])
    summary['额外检索']=dict(Counter(i[-1]for i in supplement))
    data(OUT/'coverage.json',summary)
    note=['# 页面差异与补采','', '以下是本宠技能测试页缺少的记录。原始查询结果见 independent 文件夹。仅基础描述或没有文字的投稿均不计入详细解析。','',
          '|编号|宠物|技能|独立检索|','|---|---|---|---|']
    for pid,pet,name,status in supplement:
        note.append(f'|{pid}|{pet}|{name}|{status}|')
        file=OUT/'pets'/f'{pid}.md'
        if name in details:
            obj=details[name]
            save(file,file.read_text('utf8')+f"\n\n## 补采 · {name}（{status}）\n\n"+obj['正文'].replace('*','\\*')+f"\n\n[来源](../{obj['文件']})　"+obj['来源'])
    note+=['','投稿栏展示第一份可见投稿的文字，仅命中标签不计完整解析。不同投稿的原文、署名与日期请查看 independent 对应文件。']
    save(OUT/'补采.md','\n'.join(note))
    idx=OUT/'目录.md'
    save(idx,idx.read_text('utf8')+'\n\n[补采和缺项](补采.md) · [数据库配招](数据库配招.json) · [独立检索](独立技能.json)\n')
    print(summary['配招来源'],summary['额外检索'])
    assert len(allpets)==len({p['编号'] for p in allpets})
    assert all(s['正文'] and (RAW/s['文件']).is_file() for r in allpets for s in r['条目'])
    assert len(table)==len(refs)
    target=OUT.parent/'Roco攻略-技能与血脉.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for f in OUT.rglob('*'):
            if f.is_file() and f.suffix in {'.md','.txt','.json','.names','.brief','.moves'}:
                z.write(f,f.relative_to(OUT))
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        print('ZIP OK',len(z.namelist()))
if __name__=='__main__':
    main()
    bundle()
