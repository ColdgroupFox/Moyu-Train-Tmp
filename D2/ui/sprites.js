'use strict';

const TYPE_META = {
 '普通': {bg: '#8c96a8', bg2: '#5f687a', border: '#c4ccda', text: '#f6f8fc', glow: 'rgba(140,150,168,.4)'},
 '火':   {bg: '#ef5b36', bg2: '#a82914', border: '#ffad7d', text: '#fff7f2', glow: 'rgba(239,91,54,.45)'},
 '水':   {bg: '#2b95eb', bg2: '#1357a8', border: '#84d0ff', text: '#f2faff', glow: 'rgba(43,149,235,.45)'},
 '草':   {bg: '#38b55d', bg2: '#1b6f36', border: '#8ce6a3', text: '#f3fff6', glow: 'rgba(56,181,93,.45)'},
 '电':   {bg: '#eab324', bg2: '#9a6808', border: '#ffe57f', text: '#fffdf2', glow: 'rgba(234,179,36,.45)'},
 '冰':   {bg: '#48cae4', bg2: '#1d7e9e', border: '#b2f0ff', text: '#f4fdff', glow: 'rgba(72,202,228,.45)'},
 '萌':   {bg: '#ec6eb2', bg2: '#9e336f', border: '#ffb6de', text: '#fff5fa', glow: 'rgba(236,110,178,.45)'},
 '翼':   {bg: '#65b7e8', bg2: '#2e71a3', border: '#bae4ff', text: '#f5fbff', glow: 'rgba(101,183,232,.45)'},
 '土':   {bg: '#bd8346', bg2: '#75471c', border: '#ebc08d', text: '#fff9f2', glow: 'rgba(189,131,70,.45)'},
 '石':   {bg: '#9c8b70', bg2: '#5c4e3a', border: '#d6c6ae', text: '#fcfaf5', glow: 'rgba(156,139,112,.45)'},
 '虫':   {bg: '#88b836', bg2: '#4e7315', border: '#c5eb7e', text: '#f9fff0', glow: 'rgba(136,184,54,.45)'},
 '毒':   {bg: '#9a4fd4', bg2: '#5a218c', border: '#d6a4ff', text: '#fbf5ff', glow: 'rgba(154,79,212,.45)'},
 '武':   {bg: '#d96b38', bg2: '#8a3412', border: '#ffb18a', text: '#fff6f2', glow: 'rgba(217,107,56,.45)'},
 '幽灵': {bg: '#6e58c7', bg2: '#392882', border: '#b4a5ff', text: '#f7f5ff', glow: 'rgba(110,88,199,.45)'},
 '恶魔': {bg: '#59427a', bg2: '#281a40', border: '#a88cd4', text: '#f6f2ff', glow: 'rgba(120,86,170,.48)'},
 '龙':   {bg: '#d98a2b', bg2: '#80410b', border: '#ffd085', text: '#fff9ef', glow: 'rgba(217,138,43,.5)'},
 '光':   {bg: '#e6b83c', bg2: '#966b0e', border: '#fff0a6', text: '#fffdf2', glow: 'rgba(230,184,60,.5)'},
 '机械': {bg: '#5882a1', bg2: '#294861', border: '#a5cde8', text: '#f2f9ff', glow: 'rgba(88,130,161,.45)'},
 '神火': {bg: '#ff512f', bg2: '#9c1b12', border: '#ffb385', text: '#fff5f0', glow: 'rgba(255,81,47,.52)'},
 '神水': {bg: '#1aa6d9', bg2: '#0b5185', border: '#7ee6ff', text: '#f0fcff', glow: 'rgba(26,166,217,.52)'},
 '神草': {bg: '#24bd75', bg2: '#0f6640', border: '#8cf5c2', text: '#f2fff8', glow: 'rgba(36,189,117,.52)'}
};

function typeMeta(t) {
 return TYPE_META[t] || TYPE_META['普通'];
}

function typePill(t) {
 const m = typeMeta(t);
 return '<span class="type-pill" style="--tbg:' + m.bg + ';--tbg2:' + m.bg2 + ';--tbdr:' + m.border + '">' + esc(t) + '</span>';
}

const FIELD_META = {
 '':       {theme: 'none',     kind: '无场地', accent: '#7aa7e8', glow: 'rgba(122,167,232,.3)', desc: '标准对战擂台，无天气或环境加成。'},
 '暴晒':   {theme: 'sun',      kind: '天气',   accent: '#ff9d3b', glow: 'rgba(255,157,59,.45)', desc: '烈日灼照，火系威力提升、水系威力削弱。'},
 '阴雨':   {theme: 'rain',     kind: '天气',   accent: '#4ab2ff', glow: 'rgba(74,178,255,.45)', desc: '阴雨连绵，水系威力提升、火系威力削弱。'},
 '冰雹':   {theme: 'hail',     kind: '天气',   accent: '#7ce2ff', glow: 'rgba(124,226,255,.45)', desc: '冰雹降临，非冰系宠物回合末受固伤。'},
 '雷暴':   {theme: 'thunder',  kind: '天气',   accent: '#ffd84d', glow: 'rgba(255,216,77,.48)', desc: '雷云密布，电系增强并可能削减敌方 PP。'},
 '疾风':   {theme: 'wind',     kind: '天气',   accent: '#6ee7d2', glow: 'rgba(110,231,210,.45)', desc: '疾风骤起，翼系与风系相关能力获得增幅。'},
 '圣光':   {theme: 'holy',     kind: '天气',   accent: '#ffe27a', glow: 'rgba(255,226,122,.48)', desc: '圣光普照，光系增强并抑制暗影侵蚀。'},
 '血月':   {theme: 'blood',    kind: '天气',   accent: '#ff4d6d', glow: 'rgba(255,77,109,.5)', desc: '猩红血月当空，恶魔/幽灵系沸腾。'},
 '迷雾':   {theme: 'mist',     kind: '天气',   accent: '#b79eff', glow: 'rgba(183,158,255,.42)', desc: '迷雾笼罩擂台，降低双方命中判定。'},
 '陨石':   {theme: 'meteor',   kind: '天气',   accent: '#ff784f', glow: 'rgba(255,120,79,.45)', desc: '天外陨石坠落，石/火系能量激荡。'},
 '星云':   {theme: 'nebula',   kind: '天气',   accent: '#a27bff', glow: 'rgba(162,123,255,.48)', desc: '星云流转，改变属性克制关系。'},
 '曙光':   {theme: 'dawn',     kind: '天气',   accent: '#ffca78', glow: 'rgba(255,202,120,.45)', desc: '破晓曙光，行动后触发特殊重置与光辉。'},
 '暗黑城': {theme: 'darkcity', kind: '环境',   accent: '#8b68e8', glow: 'rgba(139,104,232,.45)', desc: '暗黑城废墟，恶魔与幽灵系力量涌动。'},
 '梦境':   {theme: 'dream',    kind: '环境',   accent: '#d88cff', glow: 'rgba(216,140,255,.45)', desc: '幻彩梦境，影响睡眠与精神系判定。'},
 '瘴气':   {theme: 'miasma',   kind: '环境',   accent: '#9d5ce6', glow: 'rgba(157,92,230,.45)', desc: '毒瘴弥漫，抑制非毒系回复并伴随侵蚀。'},
 '沃土':   {theme: 'soil',     kind: '环境',   accent: '#68d47a', glow: 'rgba(104,212,122,.45)', desc: '生机沃土，草/土系获得持续滋养。'},
 '龙阵':   {theme: 'dragon',   kind: '环境',   accent: '#ff9636', glow: 'rgba(255,150,54,.5)', desc: '远古龙阵开启，龙系威力与威压倍增。'},
 '化境':   {theme: 'zen',      kind: '环境',   accent: '#5ce6c8', glow: 'rgba(92,230,200,.45)', desc: '武道化境，内敛调和攻防节奏。'},
 '迷宫':   {theme: 'maze',     kind: '环境',   accent: '#8ca0c9', glow: 'rgba(140,160,201,.42)', desc: '错综迷宫，干扰换宠与先手节奏。'},
 '铁壁':   {theme: 'iron',     kind: '环境',   accent: '#6ec3f0', glow: 'rgba(110,195,240,.45)', desc: '钢铁壁垒，大幅减免直接威力伤害。'},
 '芬芳':   {theme: 'aroma',    kind: '环境',   accent: '#ff8ec7', glow: 'rgba(255,142,199,.45)', desc: '花香芬芳，柔和回复与异常净化。'},
 '海市蜃楼': {theme: 'mirage', kind: '环境',   accent: '#66d9e8', glow: 'rgba(102,217,232,.45)', desc: '海市蜃楼，虚实交错影响命中与闪避。'},
 '风林火山': {theme: 'flhs',   kind: '环境',   accent: '#ff7043', glow: 'rgba(255,112,67,.48)', desc: '风林火山战阵，疾风烈火交织。'},
 '乐园':   {theme: 'paradise', kind: '环境',   accent: '#ff7ec6', glow: 'rgba(255,126,198,.48)', desc: '萌系乐园，萌系宠物获得大幅回复与庇护。'},
 '锁定':   {theme: 'lock',     kind: '特殊',   accent: '#9aa8c7', glow: 'rgba(154,168,199,.4)', desc: '场地已被锁定，无法被常规技能替换。'}
};

function fieldMeta(name) {
 return FIELD_META[name || ''] || FIELD_META[''];
}

function fieldOrbIcon(name) {
 const m = fieldMeta(name);
 let shape = '';
 switch (name) {
  case '暴晒': case '曙光':
   shape = '<circle cx="16" cy="16" r="6" fill="' + m.accent + '"/><g stroke="' + m.accent + '" stroke-width="2" stroke-linecap="round"><path d="M16 3v3M16 26v3M3 16h3M26 16h3M6.8 6.8l2.2 2.2M23 23l2.2 2.2M25.2 6.8 23 9M9 23l-2.2 2.2"/></g>';
   break;
  case '阴雨':
   shape = '<path d="M9 18a4 4 0 0 1 0-8 5.5 5.5 0 0 1 10.6-1.4A3.8 3.8 0 0 1 22 18Z" fill="#cdeaff"/><path d="M10 21l-1.5 4M16 21l-1.5 4M22 21l-1.5 4" stroke="#5ac8ff" stroke-width="2" stroke-linecap="round"/>';
   break;
  case '冰雹':
   shape = '<g stroke="#b8f3ff" stroke-width="2" stroke-linecap="round"><path d="M16 5v22M7 10l18 12M25 10 7 22"/><circle cx="16" cy="16" r="3" fill="#ffffff"/></g>';
   break;
  case '雷暴':
   shape = '<path d="M18 4 9 17h6l-2 11 10-14h-6z" fill="#ffe04d" stroke="#fff7b8" stroke-width="1.2"/>';
   break;
  case '血月':
   shape = '<path d="M20 6a10 10 0 1 0 6 18 8.2 8.2 0 1 1-6-18z" fill="#ff4d6d"/>';
   break;
  case '乐园': case '芬芳':
   shape = '<g fill="' + m.accent + '"><circle cx="16" cy="9" r="3.5"/><circle cx="22.5" cy="14" r="3.5"/><circle cx="20" cy="21.5" r="3.5"/><circle cx="12" cy="21.5" r="3.5"/><circle cx="9.5" cy="14" r="3.5"/></g><circle cx="16" cy="16" r="3" fill="#fff59d"/>';
   break;
  case '铁壁':
   shape = '<path d="M16 4 26 9v8c0 5.5-4.3 9.4-10 11-5.7-1.6-10-5.5-10-11V9z" fill="none" stroke="#85d7ff" stroke-width="2.2"/><path d="M16 8 22 11v5c0 3.5-2.5 6-6 7-3.5-1-6-3.5-6-7v-5z" fill="rgba(133,215,255,.35)"/>';
   break;
  case '龙阵':
   shape = '<circle cx="16" cy="16" r="10.5" fill="none" stroke="#ffaa4d" stroke-width="1.8" stroke-dasharray="4 2"/><path d="M16 7l3 6 6 3-6 3-3 6-3-6-6-3 6-3z" fill="#ffcc73"/>';
   break;
  case '星云': case '梦境':
   shape = '<circle cx="16" cy="16" r="5" fill="' + m.accent + '"/><ellipse cx="16" cy="16" rx="12" ry="4.5" transform="rotate(-25 16 16)" fill="none" stroke="#e4cfff" stroke-width="1.8"/><circle cx="24" cy="9" r="1.5" fill="#fff"/>';
   break;
  default:
   shape = '<circle cx="16" cy="16" r="8" fill="none" stroke="' + m.accent + '" stroke-width="2"/><circle cx="16" cy="16" r="3" fill="' + m.accent + '"/>';
 }
 return '<svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true">' + shape + '</svg>';
}

const STATUS_META = {
 '烧伤': {color: '#ff9057', bg: 'rgba(219,68,32,.34)', short: '烧', fx: 'burn'},
 '中毒': {color: '#c985ff', bg: 'rgba(138,53,204,.34)', short: '毒', fx: 'poison'},
 '剧毒': {color: '#e09eff', bg: 'rgba(116,24,189,.42)', short: '剧', fx: 'poison'},
 '寄生': {color: '#7ee69a', bg: 'rgba(34,139,68,.36)', short: '寄', fx: 'poison'},
 '冰冻': {color: '#8cecff', bg: 'rgba(28,143,191,.38)', short: '冰', fx: 'freeze'},
 '睡眠': {color: '#9dbdff', bg: 'rgba(49,84,173,.38)', short: '眠', fx: 'sleep'},
 '沉睡': {color: '#7c9eff', bg: 'rgba(34,54,135,.45)', short: '沉', fx: 'sleep'},
 '麻醉': {color: '#ffe066', bg: 'rgba(179,134,18,.36)', short: '麻', fx: 'stun'},
 '迷惑': {color: '#ff96d1', bg: 'rgba(179,50,126,.36)', short: '迷', fx: 'stun'},
 '恐惧': {color: '#b89eff', bg: 'rgba(72,42,130,.42)', short: '恐', fx: 'fear'},
 '诅咒': {color: '#ff7a99', bg: 'rgba(156,28,62,.38)', short: '咒', fx: 'fear'},
 '束缚': {color: '#f2ba77', bg: 'rgba(153,94,30,.36)', short: '缚', fx: 'stun'}
};

const PET_ASSETS = {
 '厄影潘多拉': {id: 3407, talentId: 127},
 '泷景':       {id: 3380, talentId: 123},
 '墨菲斯':     {id: 3338, talentId: 114},
 '御械女帝':   {id: 3124, talentId: 59},
 '圣裁战龙王': {id: 3039, talentId: 44},
 '噬元械龙':   {id: 2862, talentId: 24},
 '巴哈姆特':   {id: 3172, talentId: 78},
 '海芙约忒':   {id: 3092, talentId: 46},
 '破晓凯瑞尔': {id: 2585, talentId: 0},
 '圣湮伊莱娜': {id: 2810, talentId: 24},
 '塞勒姆':     {id: 3362, talentId: 118},
 '弥迹辛西娅': {id: 3262, talentId: 99},
 '翡翠皇后':   {id: 3152, talentId: 81},
 '戮影龙皇':   {id: 3019, talentId: 45},
 '诺格佩勒':   {id: 2962, talentId: 34},
 '美狄亚':     {id: 2928, talentId: 0},
 '伊瑟拉':     {id: 2920, talentId: 29},
 '伊里斯':     {id: 3422, talentId: 132},
 '伊莉斯':     {id: 3423, talentId: 132},
 '艾克斯菲特': {id: 3409, talentId: 128},
 '赑瑞玄龟':   {id: 3361, talentId: 121},
 '赛诺拉斯':   {id: 3309, talentId: 110},
 '艾莉丝贝斯': {id: 3308, talentId: 107},
 '乾坤武圣':   {id: 3316, talentId: 108},
 '希柯莉':     {id: 3285, talentId: 102},
 '琴澜鸣鹤':   {id: 3266, talentId: 98},
 '俄尔普斯':   {id: 3244, talentId: 95},
 '钧霆奥德诺': {id: 3220, talentId: 92},
 '安麦伦':     {id: 3226, talentId: 88},
 '伊西希斯':   {id: 3219, talentId: 91},
 '卡利俄珀':   {id: 3201, talentId: 84},
 '砾尊狂狮':   {id: 3159, talentId: 76},
 '阿尔贝西':   {id: 3164, talentId: 70},
 '赫苏':       {id: 3138, talentId: 61},
 '谟玛乌图':   {id: 3117, talentId: 51}
};

function syncMetaAssets(meta) {
 if (!meta || !meta.pets) return;
 for (const [name, info] of Object.entries(meta.pets)) {
  if (info.pid) PET_ASSETS[name] = {id: info.pid, talentId: info.talent_id || 0};
  if (info.crest && typeof crests !== 'undefined' && !crests[name]) crests[name] = info.crest;
 }
}

const STATUS_ICONS = {
 '烧伤': 'burn', '中毒': 'poison', '剧毒': 'toxic', '寄生': 'leech',
 '冰冻': 'freeze', '睡眠': 'sleep', '沉睡': 'nightmare', '麻醉': 'paralysis',
 '迷惑': 'charm', '混乱': 'confusion', '恐惧': 'fear', '诅咒': 'curse', '束缚': 'bind'
};

const PROP_ICONS = {
 '攻击': 'stat_atk', '物攻': 'stat_atk', '防御': 'stat_def', '物防': 'stat_def',
 '魔攻': 'stat_spa', '魔抗': 'stat_spd', '速度': 'stat_spe',
 '命中': 'stat_hit', '闪避': 'stat_eva', '暴击': 'stat_crit', '精力': 'stat_hp'
};

const MARK_ICONS = {
 '魔能': 'demon_energy', '厄影': 'pandora_shadow', '灵芽': 'bud',
 '灵露': 'linglu', '灵能': 'lingneng', '着色': 'morpheus_color',
 '火力': 'equation', '龙魂': 'soul_ghost', '免疫异常': 'status_immune',
 '防踢': 'status_immune_expel', '锁强': 'suoqiang', '禁锢': 'seal',
 '限换': 'seal', '增疗': 'healing_rate_up', '减疗': 'healing_rate_down',
 '治疗反转': 'healing_invert', '禁疗': 'healing_block',
 '罡气': 'gangqi', '已打罡气': 'gangqi', '被打入罡气': 'gangqi_b',
 '寸劲': 'gangqi_cunjin', '战意': 'douqi', '乘胜': 'douqi',
 '怒气': 'chongneng', '扶影': 'fuying', '额外耗PP': 'status_extra_pp',
 '觉醒形态': 'bright_light', '属性标记': 'shiyuan', '克制标记': 'layer',
 '限伤次数': 'status_shield', '锁定': 'seal', '被动免控': 'status_immune',
 '旋律': 'linglu', '歌曲': 'bright_light', '魅惑': 'pandora_shadow',
 '花蕾': 'bud', '采撷': 'lingneng', '降疗': 'healing_rate_down',
 '举棋蓄伤': 'status_shield', '撕裂': 'gangqi_b', '反噬': 'curse',
 '理智': 'lingneng', '狂暴': 'douqi', '复生': 'bright_light',
 '物魔转换': 'shiyuan', '群体减伤': 'status_shield', '群体增伤': 'douqi',
 '锦瑟限伤': 'status_shield', '锦瑟免控': 'status_immune',
 '银心虚弱': 'healing_rate_down', '全队免暴': 'status_shield',
 '光彩': 'bright_light', '折射': 'lingneng', '演算': 'equation', '思维跳跃': 'status_immune',
 '青蚨': 'layer', '回收青蚨': 'equation', '湮影': 'pandora_shadow', '回溯': 'linglu', '协律': 'bright_light', '被回溯': 'seal',
 '魔障': 'curse', '斩业之力': 'douqi', '舞伴': 'morpheus_sketch', '裁虹之姿': 'bright_light', '烬羽之姿': 'fuying', '共鸣之势': 'lingneng', '狩猎印记': 'gangqi_b',
 '移调': 'layer', '转调': 'layer', '音阶': 'linglu', '协奏': 'bright_light', '力天使': 'bright_light', '明光': 'bright_light', '瑜华': 'lingneng', '屠神': 'douqi', '砂金': 'equation', '瀚海减伤': 'status_shield',
 '望月': 'linglu', '盈亏复生': 'bright_light', '清醒梦': 'lingneng', '怀珠': 'status_shield', '南雁记录': 'seal', '白堕': 'pandora_shadow', '斗气': 'douqi', '游魂': 'soul_ghost',
 '狡黠': 'lingneng', '虚实': 'status_immune', '奇正': 'status_immune', '水无常形': 'shiyuan', '失稳': 'curse',
 '覆雷': 'lingneng', '展诗': 'status_immune', '灵气': 'linglu', '通灵': 'bright_light', '神鹿': 'bright_light', '墟之气': 'douqi', '火光': 'bright_light',
 '暴走': 'douqi', '节能': 'status_shield', '狂暴': 'curse', '结晶': 'linglu', '行空': 'status_shield', '重明': 'status_immune', '层岚': 'layer', '镜影': 'linglu', '复生': 'bright_light', '鸾凤': 'status_immune',
 '苏生绽放': 'bright_light', '储能': 'lingneng', '清晓减伤': 'status_shield', '下场护盾': 'status_shield', '怀霜临云': 'status_immune', '燕侠高志': 'douqi', '无属性': 'shiyuan',
 '攻击姿态': 'douqi', '防御姿态': 'status_shield', '碎岩': 'gangqi_b', '王者减伤': 'status_shield', '陷阱': 'curse',
 '鸩兽形态': 'douqi', '蔷薇形态': 'linglu', '柔如限伤': 'status_shield', '圣光祝福': 'bright_light', '太初觉醒': 'bright_light', '太初减伤': 'status_shield',
 '剑意': 'douqi', '剑气': 'gangqi_b', '伪防控': 'status_shield', '完美': 'bright_light', '残影': 'lingneng', '满幅': 'douqi', '相纸': 'linglu',
 '时尚搭配': 'status_immune', '帽子': 'seal', '衣裳': 'seal', '鞋子': 'seal', '维C能量': 'status_shield', '提神限伤': 'status_shield', '橙皮陷阱': 'curse', '魔力樱桃': 'status_immune',
 '阳': 'douqi', '阴': 'linglu', '五行通变': 'status_shield', '属性交换': 'shiyuan', '威力交换': 'equation', '幽魂': 'soul_ghost', '禁制魔典': 'status_shield', '灵力': 'lingneng', '妙算': 'equation', '隐刺': 'gangqi_b', '易伤': 'curse',
 '游灵': 'soul_ghost', '游灵·威': 'soul_ghost', '游灵·变': 'soul_ghost', '灵引': 'curse', '清醒': 'linglu', '睡意': 'lingneng', '焱印': 'douqi',
 '水涛': 'linglu', '导弹': 'gangqi_b', '战斧': 'douqi', '火焰标记': 'curse', '余威': 'douqi', '豪炎之印': 'curse',
 '火羽': 'douqi', '天火': 'curse', '血之传承': 'curse', '属性印记': 'shiyuan', '层岚': 'gangqi_b', '猎血': 'curse', '法阵': 'soul_ghost', '攻击增益': 'douqi', '防御增益': 'status_shield',
 '仇恨': 'curse', '火舞': 'douqi', '紫岩壁垒': 'status_shield', '青天限伤': 'status_shield',
 '花瓣': 'bud', '浮映': 'bright_light', '沉没法阵': 'seal', '乱码': 'curse', '饱食度': 'lingneng', '零落': 'layer', '果汁': 'linglu', '毒素': 'poison', '荷露': 'linglu', '莲花法宝': 'bright_light',
 '雾灵': 'linglu', '仗剑': 'douqi', '庆典值': 'bright_light', '庆典状态': 'bright_light', '鸣音': 'linglu', '演奏': 'bright_light', '时轮': 'equation', '律典': 'seal', '晨星': 'bright_light', '堕落': 'pandora_shadow', '蛊惑': 'curse', '谎言': 'pandora_shadow', '铁壁双损': 'status_extra_pp', '电子': 'lingneng', '激发态': 'douqi', '基态': 'status_shield', '狩猎记录': 'equation', '予夺增强': 'douqi',
 '功力': 'douqi', '糖果': 'lingneng', '天雷': 'bright_light', '地火': 'douqi', '怒火': 'douqi', '焰影': 'fuying', '凌波': 'linglu',
 '星穹阵': 'bright_light', '冰雪': 'status_shield', '冰晶': 'linglu', '雷暴增强': 'douqi',
 '原焰': 'douqi', '飞天': 'bright_light', '月蚀': 'linglu', '灼伤': 'curse', '晨曦形态': 'bright_light', '初阳形态': 'douqi',
 '逆转': 'seal', '争先': 'bright_light', '地爆': 'curse',
 '天使形态': 'bright_light', '恶魔形态': 'pandora_shadow', '毓秀': 'bright_light', '钟灵': 'lingneng'
};

function statusIconUrl(text) {
 for (const [k, f] of Object.entries(STATUS_ICONS)) {
  if (text === k || text.startsWith(k + ' ')) return 'assets/status/' + f + '.png';
 }
 for (const [k, f] of Object.entries(PROP_ICONS)) {
  if (text.startsWith(k + '+') || text.startsWith(k + '-')) return 'assets/prop/' + f + '.png';
 }
 for (const [k, f] of Object.entries(MARK_ICONS)) {
  if (text === k || text.startsWith(k + ' ')) return 'assets/marks/' + f + '.png';
 }
 return '';
}

function talentIcon(name, talentName, talentId) {
 const a = PET_ASSETS[name];
 const tid = talentId || (a && a.talentId);
 if (!tid) return '';
 return '<img class="talent-icon" src="assets/talents/' + tid + '.png" alt="' + esc(talentName || '') + '" title="血脉：' + esc(talentName || '') + '">';
}

function shieldIconHtml() {
 return '<img class="shield-img" src="assets/marks/status_shield.png" alt="护盾">';
}

function statusTagHtml(text) {
 const iconUrl = statusIconUrl(text);
 const img = iconUrl ? '<img class="chip-icon" src="' + iconUrl + '" alt="">' : '';
 const key = Object.keys(STATUS_META).find(k => text === k || text.startsWith(k + ' '));
 if (key) {
  const m = STATUS_META[key];
  return '<span class="hud-chip is-status" style="--chip-c:' + m.color + ';--chip-bg:' + m.bg + '" title="' + esc(text) + '">' + (img || '<i>' + m.short + '</i>') + esc(text) + '</span>';
 }
 if (/^[攻防魔速命闪暴].*[+-]\d+/.test(text)) {
  const up = text.includes('+');
  return '<span class="hud-chip ' + (up ? 'is-up' : 'is-down') + '" title="' + esc(text) + '">' + img + esc(text) + '</span>';
 }
 return '<span class="hud-chip is-buff" title="' + esc(text) + '">' + img + esc(text) + '</span>';
}

function petSprite(name, opts) {
 const o = opts || {};
 const p = (o.idPrefix || 'sp') + '-';
 const flip = o.side === 1 ? ' transform="translate(220,0) scale(-1,1)"' : '';
 let body = '';
 switch (name) {
  case '厄影潘多拉':
   body =
    '<defs>' +
    '<radialGradient id="' + p + 'aura" cx="50%" cy="52%" r="50%"><stop offset="0%" stop-color="#a864ff" stop-opacity=".42"/><stop offset="100%" stop-color="#221048" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + p + 'cloak" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#8b5cf6"/><stop offset="55%" stop-color="#4c2889"/><stop offset="100%" stop-color="#1e123d"/></linearGradient>' +
    '<linearGradient id="' + p + 'gold" x1="0%" y1="0%" x2="0%" y2="100%"><stop offset="0%" stop-color="#ffe08a"/><stop offset="100%" stop-color="#c48224"/></linearGradient>' +
    '</defs>' +
    '<circle cx="110" cy="116" r="88" fill="url(#' + p + 'aura)"/>' +
    '<g opacity=".85"><path d="M58 122 C28 96 22 66 44 48 C62 66 72 86 78 108Z" fill="#3a206e" stroke="#a67cff" stroke-width="1.5"/>' +
    '<path d="M162 122 C192 96 198 66 176 48 C158 66 148 86 142 108Z" fill="#3a206e" stroke="#a67cff" stroke-width="1.5"/></g>' +
    '<path d="M74 176 L86 92 L134 92 L146 176 Q110 190 74 176Z" fill="url(#' + p + 'cloak)" stroke="#c39eff" stroke-width="1.6"/>' +
    '<path d="M84 98 Q110 116 136 98 L128 158 Q110 166 92 158Z" fill="#2b1754"/>' +
    '<circle cx="110" cy="68" r="24" fill="#ffe6f2" stroke="#7c56bd" stroke-width="1.6"/>' +
    '<path d="M84 66 Q110 34 136 66 Q128 42 110 38 Q92 42 84 66Z" fill="#3b2369"/>' +
    '<path d="M95 44 L102 27 L110 40 L118 27 L125 44Z" fill="url(#' + p + 'gold)"/>' +
    '<circle cx="101" cy="69" r="3.2" fill="#a84dff"/><circle cx="119" cy="69" r="3.2" fill="#a84dff"/>' +
    '<g transform="translate(148,118)"><rect x="-15" y="-15" width="30" height="30" rx="6" fill="#2f175c" stroke="url(#' + p + 'gold)" stroke-width="2.2"/><path d="M-8 0 H8 M0 -8 V8" stroke="#e4b8ff" stroke-width="2.2"/><circle cx="0" cy="0" r="4" fill="#ff7df0"/></g>' +
    '<ellipse cx="110" cy="118" rx="76" ry="20" fill="none" stroke="#c394ff" stroke-opacity=".55" stroke-width="1.5" stroke-dasharray="8 6" transform="rotate(-14 110 118)"/>';
   break;

  case '泷景':
   body =
    '<defs>' +
    '<radialGradient id="' + p + 'aura" cx="50%" cy="54%" r="50%"><stop offset="0%" stop-color="#36e2d4" stop-opacity=".4"/><stop offset="100%" stop-color="#073d4a" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + p + 'robe" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#5cf2e4"/><stop offset="55%" stop-color="#1394a8"/><stop offset="100%" stop-color="#0b465c"/></linearGradient>' +
    '</defs>' +
    '<circle cx="110" cy="116" r="88" fill="url(#' + p + 'aura)"/>' +
    '<path d="M36 146 Q56 96 106 112 Q158 128 182 84 Q172 138 126 154 Q76 168 36 146Z" fill="#20c7cc" fill-opacity=".34" stroke="#85fff7" stroke-width="1.5"/>' +
    '<path d="M76 178 L90 92 L130 92 L144 178 Q110 188 76 178Z" fill="url(#' + p + 'robe)" stroke="#a6fff9" stroke-width="1.5"/>' +
    '<path d="M90 94 L110 124 L130 94" fill="none" stroke="#e0fffc" stroke-width="2"/>' +
    '<circle cx="110" cy="68" r="22" fill="#eafffd" stroke="#2299a8" stroke-width="1.5"/>' +
    '<path d="M86 64 Q110 34 134 64 Q124 44 110 42 Q96 44 86 64Z" fill="#0d697a"/>' +
    '<circle cx="102" cy="69" r="3" fill="#0c8599"/><circle cx="118" cy="69" r="3" fill="#0c8599"/>' +
    '<circle cx="158" cy="84" r="14" fill="#68fff2" fill-opacity=".42" stroke="#c2fffb" stroke-width="2"/><circle cx="154" cy="79" r="4" fill="#ffffff" fill-opacity=".8"/>';
   break;

  case '墨菲斯':
   body =
    '<defs>' +
    '<radialGradient id="' + p + 'aura" cx="50%" cy="52%" r="50%"><stop offset="0%" stop-color="#6fa8ff" stop-opacity=".4"/><stop offset="100%" stop-color="#14234a" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + p + 'cape" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#87b8ff"/><stop offset="60%" stop-color="#3a5ba8"/><stop offset="100%" stop-color="#1a2954"/></linearGradient>' +
    '</defs>' +
    '<circle cx="110" cy="116" r="88" fill="url(#' + p + 'aura)"/>' +
    '<path d="M44 156 Q72 128 110 134 Q148 140 178 112" fill="none" stroke="#a6cbff" stroke-width="9" stroke-linecap="round" opacity=".45"/>' +
    '<path d="M72 178 L88 90 L132 90 L148 178 Q110 186 72 178Z" fill="url(#' + p + 'cape)" stroke="#bdd8ff" stroke-width="1.5"/>' +
    '<circle cx="110" cy="66" r="22" fill="#f2f6ff" stroke="#4263b3" stroke-width="1.5"/>' +
    '<path d="M86 64 Q110 34 134 64 Q122 44 110 42 Q98 44 86 64Z" fill="#273c75"/>' +
    '<circle cx="102" cy="67" r="3" fill="#3b6ef5"/><circle cx="118" cy="67" r="3" fill="#3b6ef5"/>' +
    '<g transform="translate(154,108) rotate(32)"><rect x="-4" y="-36" width="8" height="58" rx="3" fill="#d9b372" stroke="#664416" stroke-width="1.2"/><path d="M-5 22 L0 36 L5 22Z" fill="#3b9eff"/></g>' +
    '<circle cx="56" cy="96" r="6" fill="#ff7eb6"/><circle cx="66" cy="82" r="5" fill="#63e6be"/><circle cx="48" cy="80" r="4.5" fill="#ffd43b"/>';
   break;

  case '御械女帝':
   body =
    '<defs>' +
    '<radialGradient id="' + p + 'aura" cx="50%" cy="52%" r="50%"><stop offset="0%" stop-color="#ff8c42" stop-opacity=".42"/><stop offset="100%" stop-color="#4d180c" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + p + 'armor" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#ffb86b"/><stop offset="50%" stop-color="#c94b28"/><stop offset="100%" stop-color="#5e1b10"/></linearGradient>' +
    '</defs>' +
    '<circle cx="110" cy="116" r="88" fill="url(#' + p + 'aura)"/>' +
    '<g stroke="#ffd18c" stroke-width="1.5" fill="#9c3219">' +
    '<polygon points="44,82 78,96 70,118 36,104"/><polygon points="176,82 142,96 150,118 184,104"/>' +
    '<polygon points="48,130 78,124 74,144 42,150"/><polygon points="172,130 142,124 146,144 178,150"/></g>' +
    '<path d="M78 176 L88 90 L132 90 L142 176 Q110 186 78 176Z" fill="url(#' + p + 'armor)" stroke="#ffd599" stroke-width="1.6"/>' +
    '<circle cx="110" cy="120" r="10" fill="#ffea85" stroke="#ffffff" stroke-width="2"/>' +
    '<circle cx="110" cy="66" r="22" fill="#fff2e6" stroke="#c45029" stroke-width="1.5"/>' +
    '<path d="M88 52 L98 30 L110 46 L122 30 L132 52Z" fill="#ffd273" stroke="#994213" stroke-width="1.4"/>' +
    '<circle cx="102" cy="67" r="3" fill="#ff6229"/><circle cx="118" cy="67" r="3" fill="#ff6229"/>';
   break;

  case '圣裁战龙王':
   body =
    '<defs>' +
    '<radialGradient id="' + p + 'aura" cx="50%" cy="52%" r="50%"><stop offset="0%" stop-color="#ffbf3f" stop-opacity=".46"/><stop offset="100%" stop-color="#572408" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + p + 'scale" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#ffe37a"/><stop offset="55%" stop-color="#d97b1e"/><stop offset="100%" stop-color="#752b09"/></linearGradient>' +
    '</defs>' +
    '<circle cx="110" cy="116" r="90" fill="url(#' + p + 'aura)"/>' +
    '<path d="M68 118 L24 54 L66 72 L86 96Z" fill="#b84a16" stroke="#ffe18c" stroke-width="1.6"/>' +
    '<path d="M152 118 L196 54 L154 72 L134 96Z" fill="#b84a16" stroke="#ffe18c" stroke-width="1.6"/>' +
    '<path d="M74 176 L88 86 L132 86 L146 176 Q110 188 74 176Z" fill="url(#' + p + 'scale)" stroke="#ffe8a3" stroke-width="1.8"/>' +
    '<polygon points="110,104 122,124 110,144 98,124" fill="#fff2a6" stroke="#ff7e29" stroke-width="1.6"/>' +
    '<path d="M88 64 L100 34 L110 48 L120 34 L132 64 L122 86 H98Z" fill="#ffcf5c" stroke="#8c3b0e" stroke-width="1.6"/>' +
    '<circle cx="102" cy="65" r="3.2" fill="#ff3b1f"/><circle cx="118" cy="65" r="3.2" fill="#ff3b1f"/>';
   break;

  case '噬元械龙':
   body =
    '<defs>' +
    '<radialGradient id="' + p + 'aura" cx="50%" cy="52%" r="50%"><stop offset="0%" stop-color="#4fd2ff" stop-opacity=".44"/><stop offset="100%" stop-color="#0b2338" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="' + p + 'steel" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#b4d2e8"/><stop offset="55%" stop-color="#4e7494"/><stop offset="100%" stop-color="#1e354a"/></linearGradient>' +
    '</defs>' +
    '<circle cx="110" cy="116" r="90" fill="url(#' + p + 'aura)"/>' +
    '<polygon points="74,116 26,64 46,102 78,124" fill="#3a5d7a" stroke="#7de2ff" stroke-width="1.6"/>' +
    '<polygon points="146,116 194,64 174,102 142,124" fill="#3a5d7a" stroke="#7de2ff" stroke-width="1.6"/>' +
    '<polygon points="74,176 86,88 134,88 146,176 110,186" fill="url(#' + p + 'steel)" stroke="#a3e5ff" stroke-width="1.8"/>' +
    '<circle cx="110" cy="122" r="14" fill="#17344d" stroke="#6ce5ff" stroke-width="2.4"/><circle cx="110" cy="122" r="6" fill="#9bf2ff"/>' +
    '<polygon points="86,66 98,38 110,48 122,38 134,66 124,86 96,86" fill="#7da4c4" stroke="#bcebff" stroke-width="1.6"/>' +
    '<rect x="98" y="61" width="9" height="4.5" rx="2" fill="#5ce8ff"/><rect x="113" y="61" width="9" height="4.5" rx="2" fill="#5ce8ff"/>';
   break;

  default:
   return petPortrait(name, 136, (o.idPrefix || 'sp') + '-fb');
 }
 return '<svg class="pet-svg" viewBox="0 0 220 220" aria-hidden="true"><g' + flip + '>' + body + '</g></svg>';
}

function petPortrait(name, size, idPrefix) {
 const s = size || 52;
 const crest = crests[name];
 const asset = PET_ASSETS[name];
 if (!crest && !asset) return badge(name, s);
 const [c, d, path] = crest || ['#5d78a8', '#25395e', ''];
 const gid = (idPrefix || 'pt') + '-' + Math.random().toString(36).slice(2, 7);
 const svgFallback = '<svg class="portrait-fallback" width="' + s + '" height="' + s + '" viewBox="0 0 48 48" aria-hidden="true">' +
  '<defs><linearGradient id="' + gid + '" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="' + c + '"/><stop offset="100%" stop-color="' + d + '"/></linearGradient></defs>' +
  '<circle cx="24" cy="24" r="22" fill="url(#' + gid + ')"/>' +
  (path ? '<g transform="translate(5,5) scale(.79)"><path fill="#ffffff" fill-rule="evenodd" d="' + path + '"/></g>' : '') +
  '</svg>';
 const img = asset ? '<img class="pet-avatar-img" src="assets/pets/' + asset.id + '.png" alt="' + esc(name) + '" width="' + s + '" height="' + s + '">' : '';
 return '<span class="portrait" style="width:' + s + 'px;height:' + s + 'px">' + svgFallback + img + '</span>';
}
