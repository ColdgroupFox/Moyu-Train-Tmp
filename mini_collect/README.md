# Roco攻略独立采集器

现成数据从 [目录](results/roco/目录.md) 开始。all.json 为各宠技能测试页，数据库配招.json 按项目配招逐行关联，独立技能.json 为额外搜索结果。补采.md 单列缺项与投稿，投稿只摘要第一份，其他版本请看 independent 中的原文。raw 保留原始页面文字，图片不做识别。覆盖表示有对应文字，不代表机制已经验证。

## 刷新方法

在此目录打开 PowerShell 7，使用 Python 3.10 或更高版本。重新采集前如需保留旧数据，请先另存 results 下的 ZIP。

1. 打开 QQ 小程序 Roco攻略，保持默认竖窗比例，进入搜索的宠物页并先搜出任意宠物。执行 `./collect.ps1 -Expand`，已存页会跳过。强制重读指定编号用 `./collect.ps1 -Expand -Only 2696,3152`。
2. 执行 `python -B export.py` 生成初步索引。宠物取自上级 output 的 CSV 和本目录 extras.csv。
3. 在小程序切换到搜索的技能页，另开 PowerShell 7 执行 `./supplement.ps1`。只重试没有详情文件的指定技能可用 `./supplement.ps1 -Skill '坚壁'`。这一步会把技能名写入剪贴板。
4. 执行 `python -B bundle.py` 合并、打包并校验。只重新整理数据时直接执行这一步。

采集通过 Windows 无障碍文字接口读取，使用鼠标和键盘操作当前窗口。请保持窗口无遮挡，按住 Esc 或在 results/roco 下创建 STOP 文件可中断，续跑前移走 STOP。界面改版、搜索命中多个同名片段或无文字投稿时，请核查补采清单。
