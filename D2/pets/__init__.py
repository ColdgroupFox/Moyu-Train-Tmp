"""内置宠物与共用技能插件注册入口。"""
from pets.skills import (
    SKILL_REGISTRY,
    register_skill,
    unregister_skill,
    get_skill,
    run_registered_skill,
    run_registered_skill_after,
    check_registered_skill_certain,
    run_registered_skill_miss,
    check_registered_skill_force_miss,
    all_registered_skill_tips,
)
from pets.registry import (
    REGISTRY,
    DEFAULT_ROSTER,
    register,
    unregister,
    get_plugin,
    registered_sets,
    is_self_target_skill,
    is_protected_skill,
    is_own_restore_exception,
    is_confusion_immune_skill,
    is_ignore_bind_skill,
    is_automatic_skill,
    get_entry_shield,
    all_skill_tips,
    all_crests,
)
import pets.common_skills  # noqa: F401
from pets.pandora import PandoraPlugin
from pets.longjing import LongjingPlugin
from pets.morpheus import MorpheusPlugin
from pets.empress import EmpressPlugin
from pets.dragon_king import DragonKingPlugin
from pets.mech_dragon import MechDragonPlugin
from pets.bahamut import BahamutPlugin
from pets.hafyote import HafyotePlugin
from pets.dawn_kariel import DawnKarielPlugin
from pets.saint_elena import SaintElenaPlugin
from pets.salem import SalemPlugin
from pets.cynthia import CynthiaPlugin
from pets.emerald_queen import EmeraldQueenPlugin
from pets.shadow_dragon import ShadowDragonPlugin
from pets.nogpele import NogpelePlugin
from pets.medea import MedeaPlugin
from pets.ysera import YseraPlugin
from pets.iris import IrisPlugin, ElisPlugin
from pets.exfett import ExfettPlugin
from pets.xuangui import XuanguiPlugin
from pets.sainolas import SainolasPlugin
from pets.elisabeth import ElisabethPlugin
from pets.qiankun import QiankunPlugin
from pets.xikeli import XikeliPlugin
from pets.qinlan import QinlanPlugin
from pets.orpheus import OrpheusPlugin
from pets.audeno import AudenoPlugin
from pets.anmailun import AnmailunPlugin
from pets.isis import IsisPlugin
from pets.calliope import CalliopePlugin
from pets.lizun_lion import LizunLionPlugin
from pets.albesi import AlbesiPlugin
from pets.hesu import HesuPlugin
from pets.momautu import MomautuPlugin
from pets.qingzhong import QingzhongPlugin
from pets.yunjuyaolu import YunjuyaoluPlugin
from pets.huangming import HuangmingPlugin
from pets.shelly import ShellyPlugin
from pets.wing_king import WingKingPlugin
from pets.phoenix import PhoenixPlugin
from pets.light_peacock import LightPeacockPlugin
from pets.water_king import WaterKingPlugin
from pets.normal_king import NormalKingPlugin
from pets.chaos_stone import ChaosStonePlugin
from pets.tayun import TayunPlugin
from pets.holy_cute import HolyCutePlugin
from pets.venom_king import (
    HuanzhenPlugin,
    RuyiVenomPlugin,
    ManyuDuhouPlugin,
    JinyingXianziPlugin,
    ZiweiLangerPlugin,
)
from pets.feier import LongzhiFeierPlugin, ChunzhiFeierPlugin
from pets.suijing_binglongwang import SuijingBinglongwangPlugin
from pets.tiya import TiyaPlugin
from pets.moshen_wuwang import MoshenWuwangPlugin
from pets.aoqian import AoqianPlugin
from pets.zemiya import ZemiyaPlugin
from pets.hailabi import HailabiPlugin
from pets.cangliu import CangliuPlugin
from pets.hela import HelaPlugin
from pets.qingqiong_lingquan import QingqiongLingquanPlugin
from pets.qingshui_nvhuang import QingshuiNvhuangPlugin
from pets.keshuiwang import KeshuiwangPlugin
from pets.fengxue_aoshuang import FengxueAoshuangPlugin
from pets.qiwang_cilu import QiwangCiluPlugin
from pets.light_shelly import LightShellyPlugin
from pets.zhaoxi import ZhaoxiPlugin
from pets.frost_thorn import FrostThornPlugin
from pets.shurong import ShurongPlugin
from pets.maodou_xiaoyu import MaodouXiaoyuPlugin
from pets.holy_cute_gold import HolyCuteGoldPlugin
from pets.jinyao_zhaoyuan import JinyaoZhaoyuanPlugin
from pets.fuying_ranger import FuyingRangerPlugin
from pets.selenas import SelenasPlugin
from pets.dujiao_jinqi import DujiaoJinqiPlugin
from pets.kongming import KongmingPlugin
from pets.jiyeliao import JiyeliaoPlugin
from pets.huayan_mengshao import HuayanMengshaoPlugin
from pets.tenglan import TenglanPlugin
from pets.xuanguang_jinyao import XuanguangJinyaoPlugin
from pets.weihuang_leinuo import WeihuangLeinuoPlugin
from pets.ninghun_ebao import NinghunEbaoPlugin
from pets.tingni import TingniPlugin
from pets.zhulei import ZhuleiPlugin
from pets.metal_garurumon import MetalGarurumonPlugin
from pets.wargreymon import WarGreymonPlugin
from pets.jilu_haoyan import JiluHaoyanPlugin
from pets.lingrui_zhuque import LingruiZhuquePlugin
from pets.taoyao import TaoyaoPlugin
from pets.jiye_mowang import JiyeMowangPlugin
from pets.xitaer import XitaerPlugin
from pets.shixiaoyun import ShixiaoyunPlugin
from pets.dark_peacock import DarkPeacockPlugin
from pets.suye_paer import SuyePaerPlugin
from pets.poqi_youwang import PoqiYouwangPlugin
from pets.zhanyue_panlong import ZhanyuePanlongPlugin
from pets.kailusi import KailusiPlugin
from pets.huiyue_tuwang import HuiyueTuwangPlugin
from pets.tianji_leiwang import TianjiLeiwangPlugin
from pets.lingxi_paer import LingxiPaerPlugin
from pets.shengling_caowang import ShenglingCaowangPlugin
from pets.aiselibei import AiselibeiPlugin
from pets.bengtian_yuzun import BengtianYuzunPlugin
from pets.haoyan_zhanshen import HaoyanZhanshenPlugin
from pets.lichun import LichunPlugin
from pets.chaike_siji import ChaikeSijiPlugin
from pets.shunshun import PuzhiShunshunPlugin, JinzhiShunshunPlugin
from pets.luosen_mier import LuosenMierPlugin
from pets.shuoji_xila import ShuojiXilaPlugin
from pets.mianjing_aila import MianjingAilaPlugin
from pets.disipeier import DisipeierPlugin
from pets.daoniunai_chaike import DaoniunaiChaikePlugin
from pets.dabizi_dingdong import DabiziDingdongPlugin
from pets.lanyi_chunmeng import LanyiChunmengPlugin
from pets.mingguang_qilian import MingguangQilianPlugin
from pets.haoyue_luoshen import HaoyueLuoshenPlugin
from pets.heshang_xianling import HeshangXianlingPlugin
from pets.eling_zongzhang import ElingZongzhangPlugin
from pets.huanmeng_tianshi import HuanmengTianshiPlugin
from pets.chengyang_qingling import ChengyangQinglingPlugin
from pets.lvteng_xieling import LvtengXielingPlugin
from pets.ailisaiya import AilisaiyaPlugin
from pets.xielv_dimo import XielvDimoPlugin
from pets.lucifer import LuciferPlugin
from pets.zhiyan_shuaishuai import ZhiyanShuaishuaiPlugin
from pets.shuijing_juren import ShuijingJurenPlugin
from pets.yanlin_xiyi import YanlinXiyiPlugin
from pets.wuying_lingxian import WuyingLingxianPlugin
from pets.heixiaohu import HeixiaohuPlugin
from pets.kongling_tangxin import KonglingTangxinPlugin
from pets.honggu_yuanshuai import HongguYuanshuaiPlugin
from pets.chiyi_maoniu import ChiyiMaoniuPlugin
from pets.shuoguo_gelan import ShuoguoGelanPlugin
from pets.jidou_kuiyin import JidouKuiyinPlugin
from pets.shenhai_chisha import ShenhaiChishaPlugin
from pets.yanmei_dina import YanmeiDinaPlugin
from pets.hongxia_yichong import HongxiaYichongPlugin
from pets.luhong import LuhongPlugin
from pets.suoer import SuoerPlugin
from pets.zhensha_xuanwu import ZhenshaXuanwuPlugin
from pets.anulani import AnulaniPlugin
from pets.quantianshi_siyi import QuantianshiSiyiPlugin
from pets.meihua_deerle import MeihuaDeerlePlugin
from pets.shuangtong_dingding import ShuangtongDingdingPlugin
from pets.wangpai_lingmao import WangpaiLingmaoPlugin
from pets.donggua_dundun import DongguaDundunPlugin
from pets.leijia import LeijiaPlugin
from pets.lanyi_shuiling import LanyiShuilingPlugin
from pets.fuxi_shuiling import FuxiShuilingPlugin
from pets.mengyan_ziluo import MengyanZiluoPlugin
from pets.shenyu_xiuluowang import ShenyuXiuluowangPlugin
from pets.lanyue_shengnv import LanyueShengnvPlugin
from pets.daianna import DaiannaPlugin
from pets.douzhan_shengfo import DouzhanShengfoPlugin
from pets.chenxi_kailuer import ChenxiKailuerPlugin
from pets.yiming import YimingPlugin
from pets.yuanxi_baie import YuanxiBaiePlugin
from pets.mowei_zhanmao import MoweiZhanmaoPlugin
from pets.nitian_xuanwu import NitianXuanwuPlugin
from pets.huoyun_xieshen import HuoyunXieshenPlugin
from pets.guimei_xueying import GuimeiXueyingPlugin
from pets.yaoyang_tuwang import YaoyangTuwangPlugin
from pets.aergesi import AergesiPlugin
from pets.saishier import SaishierPlugin
from pets.chaofan_maqiu import ChaofanMaqiuPlugin
from pets.shengyu_baihu import ShengyuBaihuPlugin
from pets.hesitiya import HesitiyaPlugin
from pets.xianfeng_junzhu import XianfengJunzhuPlugin
from pets.xingyao_dujiaoshou import XingyaoDujiaoshouPlugin
from pets.lixia import LixiaPlugin
from pets.xishengshou_baie import XishengshouBaiePlugin
from pets.shihun_zhanlongwang import ShihunZhanlongwangPlugin
from pets.meiying_youlan import MeiyingYoulanPlugin
from pets.mieque_zhanlongwang import MiequeZhanlongwangPlugin
from pets.cangyi_tianshi import CangyiTianshiPlugin

for _plugin in (
    PandoraPlugin(),
    LongjingPlugin(),
    MorpheusPlugin(),
    EmpressPlugin(),
    DragonKingPlugin(),
    MechDragonPlugin(),
):
    register(_plugin, default=True)

for _plugin in (
    BahamutPlugin(),
    HafyotePlugin(),
    DawnKarielPlugin(),
    SaintElenaPlugin(),
    SalemPlugin(),
    CynthiaPlugin(),
    EmeraldQueenPlugin(),
    ShadowDragonPlugin(),
    NogpelePlugin(),
    MedeaPlugin(),
    YseraPlugin(),
    IrisPlugin(),
    ElisPlugin(),
    ExfettPlugin(),
    XuanguiPlugin(),
    SainolasPlugin(),
    ElisabethPlugin(),
    QiankunPlugin(),
    XikeliPlugin(),
    QinlanPlugin(),
    OrpheusPlugin(),
    AudenoPlugin(),
    AnmailunPlugin(),
    IsisPlugin(),
    CalliopePlugin(),
    LizunLionPlugin(),
    AlbesiPlugin(),
    HesuPlugin(),
    MomautuPlugin(),
    QingzhongPlugin(),
    YunjuyaoluPlugin(),
    HuangmingPlugin(),
    ShellyPlugin(),
    WingKingPlugin(),
    PhoenixPlugin(),
    LightPeacockPlugin(),
    WaterKingPlugin(),
    NormalKingPlugin(),
    ChaosStonePlugin(),
    TayunPlugin(),
    HolyCutePlugin(),
    HuanzhenPlugin(),
    RuyiVenomPlugin(),
    LightShellyPlugin(),
    ZhaoxiPlugin(),
    FrostThornPlugin(),
    ShurongPlugin(),
    MaodouXiaoyuPlugin(),
    HolyCuteGoldPlugin(),
    JinyaoZhaoyuanPlugin(),
    FuyingRangerPlugin(),
    SelenasPlugin(),
    DujiaoJinqiPlugin(),
    KongmingPlugin(),
    JiyeliaoPlugin(),
    HuayanMengshaoPlugin(),
    TenglanPlugin(),
    XuanguangJinyaoPlugin(),
    WeihuangLeinuoPlugin(),
    NinghunEbaoPlugin(),
    TingniPlugin(),
    ZhuleiPlugin(),
    MetalGarurumonPlugin(),
    WarGreymonPlugin(),
    JiluHaoyanPlugin(),
    LingruiZhuquePlugin(),
    TaoyaoPlugin(),
    JiyeMowangPlugin(),
    XitaerPlugin(),
    ShixiaoyunPlugin(),
    DarkPeacockPlugin(),
    SuyePaerPlugin(),
    PoqiYouwangPlugin(),
    ZhanyuePanlongPlugin(),
    KailusiPlugin(),
    HuiyueTuwangPlugin(),
    TianjiLeiwangPlugin(),
    LingxiPaerPlugin(),
    ShenglingCaowangPlugin(),
    AiselibeiPlugin(),
    BengtianYuzunPlugin(),
    HaoyanZhanshenPlugin(),
    LichunPlugin(),
    ChaikeSijiPlugin(),
    PuzhiShunshunPlugin(),
    JinzhiShunshunPlugin(),
    LuosenMierPlugin(),
    ShuojiXilaPlugin(),
    MianjingAilaPlugin(),
    DisipeierPlugin(),
    DaoniunaiChaikePlugin(),
    DabiziDingdongPlugin(),
    LanyiChunmengPlugin(),
    MingguangQilianPlugin(),
    HaoyueLuoshenPlugin(),
    HeshangXianlingPlugin(),
    ElingZongzhangPlugin(),
    HuanmengTianshiPlugin(),
    ChengyangQinglingPlugin(),
    LvtengXielingPlugin(),
    AilisaiyaPlugin(),
    XielvDimoPlugin(),
    LuciferPlugin(),
    ZhiyanShuaishuaiPlugin(),
    ShuijingJurenPlugin(),
    YanlinXiyiPlugin(),
    WuyingLingxianPlugin(),
    HeixiaohuPlugin(),
    KonglingTangxinPlugin(),
    HongguYuanshuaiPlugin(),
    ChiyiMaoniuPlugin(),
    ShuoguoGelanPlugin(),
    JidouKuiyinPlugin(),
    ShenhaiChishaPlugin(),
    YanmeiDinaPlugin(),
    HongxiaYichongPlugin(),
    LuhongPlugin(),
    SuoerPlugin(),
    ZhenshaXuanwuPlugin(),
    AnulaniPlugin(),
    QuantianshiSiyiPlugin(),
    MeihuaDeerlePlugin(),
    ShuangtongDingdingPlugin(),
    WangpaiLingmaoPlugin(),
    DongguaDundunPlugin(),
    LeijiaPlugin(),
    LanyiShuilingPlugin(),
    FuxiShuilingPlugin(),
    MengyanZiluoPlugin(),
    ShenyuXiuluowangPlugin(),
    LanyueShengnvPlugin(),
    DaiannaPlugin(),
    DouzhanShengfoPlugin(),
    ChenxiKailuerPlugin(),
    YimingPlugin(),
    YuanxiBaiePlugin(),
    MoweiZhanmaoPlugin(),
    NitianXuanwuPlugin(),
    HuoyunXieshenPlugin(),
    GuimeiXueyingPlugin(),
    YaoyangTuwangPlugin(),
    AergesiPlugin(),
    SaishierPlugin(),
    ChaofanMaqiuPlugin(),
    ShengyuBaihuPlugin(),
    HesitiyaPlugin(),
    XianfengJunzhuPlugin(),
    XingyaoDujiaoshouPlugin(),
    LixiaPlugin(),
    XishengshouBaiePlugin(),
    ShihunZhanlongwangPlugin(),
    MeiyingYoulanPlugin(),
    MiequeZhanlongwangPlugin(),
    CangyiTianshiPlugin(),
    ManyuDuhouPlugin(),
    JinyingXianziPlugin(),
    ZiweiLangerPlugin(),
    LongzhiFeierPlugin(),
    ChunzhiFeierPlugin(),
    SuijingBinglongwangPlugin(),
    TiyaPlugin(),
    MoshenWuwangPlugin(),
    AoqianPlugin(),
    ZemiyaPlugin(),
    HailabiPlugin(),
    CangliuPlugin(),
    HelaPlugin(),
    QingqiongLingquanPlugin(),
    QingshuiNvhuangPlugin(),
    KeshuiwangPlugin(),
    FengxueAoshuangPlugin(),
    QiwangCiluPlugin(),
):
    register(_plugin, default=False)
