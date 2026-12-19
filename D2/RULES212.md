# D2.12 技能效果修正

依据[论坛《PK进阶·3》](https://17roco.gamebbs.qq.com/forum.php?mod=viewthread&tid=157476)。完整计算和适用边界见[战斗机制审阅稿](战斗机制审阅稿-D2.12.md)第 4、7、8、11 节。此前的存档可迁移阵容，新版单独保存历史。

在阵容配置的“技能类别与伤害计算”里可以给单招设置基础暴击率、必暴、公式固伤。暴击率留空沿用全局，显式 0 关闭概率暴击，必暴优先于免暴。暴击、抗暴装备点数仍只记录。

以下为配置示例，不属于具体宠物的默认技能。在高级效果配置里将对象放入对应的 profiles 槽。每个配置按预设技能的原始顺序定位。原有专属效果保留。

~~~json
{
  "crit_rate": 15,
  "effects": [
    {"op":"强化反转","key":"魔攻","duration":2},
    {"op":"隐藏强化","key":"魔防","amount":0,"duration":1},
    {"op":"增疗","target":"自身","amount":25,"duration":3},
    {"op":"压低血限","amount":85,"duration":2},
    {"op":"切换形态","target":"自身","key":"觉醒"},
    {"op":"威力增幅","amount":120,"if":{"form":"觉醒"}}
  ]
}
~~~

将下面示例中的 passives 放入 initial，可在前排非异常阵亡时尝试删对方全技能 1 PP。

~~~json
{"passives":[{"when":"亡语","op":"PP","amount":-1,"all_slots":true}]}
~~~

验证命令为 python -B check_rules211.py。该白名单也包含 test_rules212，并拦截回合和回放入口。当前未进行实战、回放、训练或新版 EXE 运行验收。逐招覆盖、装备概率换算、场下亡语及变身后整套技能的自动替换仍待补证。
