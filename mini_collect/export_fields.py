"""离线整理 collect.ps1 直接读取的 Roco攻略页面，不操作小程序和模拟器。"""
from collections import Counter, defaultdict
from pathlib import Path
import json
import re
import zipfile

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "results/roco"
DEST = ROOT / "results/roco_fields"
HEADINGS = {"天气", "环境", "异常", "血脉", "技能", "场地", "特性", "状态", "印记", "特殊效果"}


def cards(path):
    lines = []
    for no, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = re.sub(r"[\ue000-\uf8ff\ufffc\u200b]", "", raw).strip()
        if line:
            lines.append((no, line))
    rows = [v for _, v in lines]
    for i, kind in enumerate(rows):
        if kind not in ("天气", "环境", "场地"):
            continue
        end = next((j for j in range(i+1, len(rows)) if rows[j] in HEADINGS), len(rows))
        title = rows.index("调整", i+1, end)
        name = rows[title-1]
        tabs = rows[i+1:title-1] or [name]
        stop = rows.index("复制来源", title, end)
        body = rows[title+1:stop]
        if (name not in tabs or len(body) < 3 or not body[-2].startswith("转自")
                or any("展开补充" in v for v in body)):
            raise ValueError((path.name, name, "标题、来源或展开状态需复查"))
        meta = (kind, name, "\n".join(v for v in body[:-2] if v != "收起补充描述"),
                body[-2], body[-1])
        yield meta, tabs, lines[title-1][0], rows[stop+1:end]


def main():
    pets = {str(p["编号"]): p for p in json.loads((SRC/"all.json").read_text(encoding="utf8"))}
    files = sorted((SRC/"raw").glob("*.txt"))
    if not all((SRC/"raw"/(pid+".txt")).exists() for pid in pets):
        raise ValueError("宠物原始页面不全")
    records, referenced = {}, defaultdict(set)
    by_pet = defaultdict(set)
    for path in files:
        pid = path.stem.split("_")[0]
        pet = pets[pid]
        labels = {(e["类型"], e["名称"]) for e in pet["条目"]}
        for meta, tabs, line, trail in cards(path):
            kind, name, body, source, date = meta
            item = records.setdefault(meta, dict(类型=kind, 名称=name, 正文=body, 来源=source,
                                               日期=date, 页面记录=[], 召唤技能=[], 召唤血脉=[], 关联异常=[]))
            for tab in tabs:
                referenced[kind, tab].add(pet["宠物"])
            by_pet[pid, kind, name].add(body)
            entry = dict(宠物=pet["宠物"], 编号=pid, 文件=path.name, 起始行=line,
                         召唤技能=[], 召唤血脉=[], 关联异常=[])
            current = None
            for value in trail:
                if value in ("召唤技能：", "召唤血脉："):
                    current = value[:-1]
                elif current and (current[2:], value) in labels:
                    entry[current].append(value)
                elif value in ("混乱", "睡眠") and value in body:
                    entry["关联异常"].append(value)
                else:
                    raise ValueError((path.name, name, value, "未知页面标签"))
            item["页面记录"].append(entry)
            for key in ("召唤技能", "召唤血脉", "关联异常"):
                item[key] = sorted(set(item[key]+entry[key]))
    supplements = json.loads((ROOT/"field_supplements.json").read_text(encoding="utf8"))
    for v in supplements:
        records[tuple(v[k] for k in ("类型", "名称", "正文", "来源", "日期"))] = v
    items = sorted(records.values(), key=lambda x: (x["类型"], x["名称"]))
    titles = Counter((v["类型"], v["名称"]) for v in items)
    missing = referenced.keys()-titles.keys()
    counts = Counter(k for k, n in titles)
    md = ["# Roco攻略 · 天气与环境", "",
          f"QQ 小程序技能测试页直接文字，共 {len(pets)} 只宠物、{len(files)} 份页面，含不同血脉页。"
          f"提取 {sum(len(x['页面记录']) for x in items)} 张效果卡，按宠物与场地去重 {len(by_pet)} 组。"
          f"另据截图补录 {len(supplements)} 条。合计天气 {counts['天气']} 种，环境 {counts['环境']} 种。", "",
          "日期沿用页面标注。召唤来源仅统计页面明确列出的技能和血脉，多标签页未显示的召唤关系不推断。"
          "同名不同正文或来源分别保留。原始文件名和行号见 all.json，对应 mini_collect/results/roco/raw。", ""]
    rules = (ROOT.parent/"D2/rules28.py").read_text(encoding="utf8")
    for key, kind in (("WEATHER", "天气"), ("ENV", "环境")):
        names = re.search(rf"^{key}\s*=\s*'([^']+)'", rules, re.M)
        if names:
            gaps = sorted(set(names[1].split()) - {n for k,n in titles if k == kind})
            md.append(f"- 模拟器{kind}名称表未采到的项目为 {'、'.join(gaps) or '无'}。")
    if missing:
        md.append("- 只有标签、没有展开卡片的项目为 " + "、".join(n for k,n in sorted(missing)))
    md += ["", "## 效果速查", "", "|类别|名称|页面原文|", "|---|---|---|"]
    for v in items:
        desc = v["正文"].replace("\n","<br>").replace("|","\\|").replace("*","\\*")
        md.append(f"|{v['类型']}|{v['名称']}|{desc}|")
    for v in items:
        k,n = v["类型"],v["名称"]
        pages = v["页面记录"]
        md += ["", f"## {k} · {n}", "", " · ".join(filter(None, (v["来源"], v["日期"]))), ""]
        if v.get("截图"):
            md += [v["简介"], "", f"[查看原始截图]({v['截图']})", ""]
        md += ["~~~text", v["正文"], "~~~", ""]
        for key in ("召唤技能", "召唤血脉", "关联异常"):
            if v[key]:
                md.append("- "+key+"　"+"、".join(v[key]))
        if pages:
            md.append("- 效果卡所在宠物页　"+"、".join(dict.fromkeys(e["宠物"] for e in pages)))
        other = referenced[k,n] - {e["宠物"] for e in pages}
        if other:
            md.append("- 另有标签但未显示该卡正文　"+"、".join(sorted(other)))
    DEST.mkdir(exist_ok=True)
    (DEST/"all.json").write_text(json.dumps(items, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    (DEST/"目录.md").write_text("\n".join(md)+"\n", encoding="utf8")
    with zipfile.ZipFile(DEST.parent/"Roco攻略-天气与环境.zip","w",zipfile.ZIP_DEFLATED) as z:
        for f in ("all.json","目录.md",*(v["截图"] for v in supplements)):
            z.write(DEST/f, f)
    print(md[2], "多版本", [k for k,v in titles.items() if v>1], "缺卡", sorted(missing))


if __name__ == "__main__":
    main()
