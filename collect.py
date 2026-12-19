"""Read public Discuz pages, comparing headings to the pinned scope without altering it."""
import argparse, json, re, time, html.parser, urllib.request
from pathlib import Path
from build import ROOT,read

class Reader(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.posts={}
        self.key=None
        self.depth=0
        self.tag=''
    def handle_starttag(self,tag,attrs):
        ident=dict(attrs).get('id') or ''
        m=re.fullmatch('postmessage_([0-9]+)',ident)
        if m:
            self.key=m[1]
            self.posts[self.key]=[]
            self.tag=tag
            self.depth=1
        elif self.key and tag==self.tag:self.depth+=1
        if self.key and tag in ('br','p','div','hr','tr','li'):self.posts[self.key].append('\n')
    def handle_endtag(self,tag):
        if self.key and tag in ('p','div','td','li'):self.posts[self.key].append('\n')
        if self.key and tag==self.tag:
            self.depth-=1
            if not self.depth:self.key=None
    def handle_data(self,text):
        if self.key:self.posts[self.key].append(text)
def parse(raw):
    for enc in ['utf-8-sig','gb18030']:
        try: text=raw.decode(enc);break
        except UnicodeError:pass
    else:raise ValueError('encoding')
    r=Reader();r.feed(text);r.close()
    if not r.posts:raise ValueError('页面没有公开帖正文，停止读取。请检查文件、访问状态或页面结构。')
    return {pid:[re.sub(r'\s+',' ',v.strip()) for v in ''.join(bits).splitlines() if v.strip()] for pid,bits in r.posts.items()}
def collect(posts,names):
    result={}
    header=re.compile(r'^(\S+)\s+(\S+?(?:变化|魔法|物理))\s+(?:(?:威力|物理)(\S+)\s+)?PP(\d+)\s+(?:PP\d+\s+)?先手值(\d+)')
    for pid,lines in posts.items():
        owner=None
        for x in lines:
            n=re.split('[ （]',x)[0]
            if n in names:
                owner=n
                continue
            if '宠物上线时间' in x:owner=None
            m=header.match(x)
            if not owner or not m:continue
            skill,kind,power,pp,speed=m.groups()
            result.setdefault(owner,[]).append([skill,kind,power or '',int(pp),int(speed),pid])
    return result
def main():
    opt=argparse.ArgumentParser()
    opt.add_argument('--mimi',type=Path,default=ROOT.parent/'Mimi/Mimi/artifacts/combat-data/20261202-163858-f5a3020d')
    opt.add_argument('--cache',type=Path,default=ROOT/'pages')
    opt.add_argument('--download',action='store_true')
    args=opt.parse_args()
    rows=read(ROOT/'input/forum.json')
    names={v['name'].strip() for v in read(args.mimi/'spirits.json')}|{r[2] for r in rows}
    args.cache.mkdir(parents=True,exist_ok=True)
    posts={}
    for page in range(1,11):
        path=args.cache/f'{page}.html'
        if not path.exists() and args.download:
            if page>1: time.sleep(2)
            url='https://17roco.gamebbs.qq.com/forum.php?mod=viewthread&tid=152843&page='+str(page)
            with urllib.request.urlopen(url,timeout=25) as res:
                raw=res.read()
            parse(raw)
            path.write_bytes(raw)
        if path.is_file():posts.update(parse(path.read_bytes()))
    if not posts:raise SystemExit('请提供公开解析帖的 1.html 至 10.html，或加 --download')
    results=collect(posts,names)
    diff={}
    for row in rows:
        name=row[2]
        old=[r[:5] for r in row[8]]
        new=results.get(name,[])
        if old!=[r[:5] for r in new]:
            diff[name]=dict(snapshot=old,observed=new)
    report=dict(posts=len(posts),scope_matches={r[2]:results[r[2]] for r in rows if r[2] in results},check=diff)
    (args.cache/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print('posts',len(posts),'pets',len(report['scope_matches']),'review',len(diff))
if __name__=='__main__': main()

