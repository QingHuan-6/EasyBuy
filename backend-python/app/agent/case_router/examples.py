"""人工编写的线上示范，不从评测集生成。history 按时间正序，keep 指保留的最近轮数。"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Case:
    history: tuple[str, ...]
    query: str
    reason: str
    intent: str
    slots: dict
    keep: int
    answer: str = ""

    def example(self):
        return dict(asdict(self), handling="direct" if self.answer else "route")


def c(query, reason, history=(), *, switch=False, **slots):
    return (query, reason, history, 0 if switch else len(history), slots)


GROUPS = {
    "product_deep": [
        c("这款水壶能装开水吗", "追问单品性能", ("看看水壶",), product="这款水壶"),
        c("第二台耗电厉害吗", "询问推荐项属性", ("推荐几台烘干机",), index=2),
        c("星河X9支持无线充吗", "指定型号", product="星河X9"),
        c("这双鞋的鞋底是什么材质", "单品参数", product="这双鞋"),
        c("云杉旅行箱保修多久", "单品保障", product="云杉旅行箱"),
    ],
    "compare_decide": [
        c("前两款哪个更轻", "多项权衡", ("想看看折叠车",), product="前两款"),
        c("羊毛和羽绒保暖性差多少", "比较材质"),
        c("这两种咖啡哪种酸度低", "比较口味", category="咖啡"),
        c("甲款和乙款帮我二选一", "候选决策"),
        c("第三个比第一个贵在哪", "比较两个序号"),
    ],
    "outfit_styling": [
        c("卡其风衣配什么鞋", "搭配已有单品", product="卡其风衣"),
        c("年会怎么穿有气质", "场合着装", scene="年会"),
        c("给这条裙子搭一套", "围绕单品搭配", ("看看牛仔裙",), product="这条裙子"),
        c("上班穿搭要显高", "整体造型", scene="上班"),
        c("白衬衫下身穿啥", "上下装搭配", product="白衬衫"),
    ],
    "category_shop_brand": [
        c("想逛逛索尼的相机", "品牌品类", brand="索尼", category="相机"),
        c("有双立人的刀具不", "品牌品类", brand="双立人", category="刀具"),
        c("只看联想的", "补充品牌", ("看看显示器",), brand="联想", category="显示器"),
        c("带我看看松下吹风机", "品牌选品", brand="松下", category="吹风机"),
        c("平板要荣耀的", "品牌选品", brand="荣耀", category="平板"),
    ],
    "category_shop_no_brand": [
        c("家里缺个晾衣架", "单品类", category="晾衣架"),
        c("有卖浴帽的吗", "品类查找", category="浴帽"),
        c(
            "再帮我挑个花洒",
            "已完成加购后切换任务",
            ("把这盒茶放进购物车",),
            switch=True,
            category="花洒",
        ),
        c("我想买个门铃", "无品牌品类", category="门铃"),
        c("电动牙刷", "新商品需求", category="电动牙刷"),
    ],
    "category_shop_complex": [
        c("一百五以内的台灯", "价格上限", category="台灯", max_price=150),
        c("两百以内", "补充预算", ("想买个键盘",), category="键盘", max_price=200),
        c("再换一批", "沿用选品需求", ("看看羊毛毯",), category="羊毛毯"),
        c(
            "找个静音又省电的冰柜",
            "多个限制",
            category="冰柜",
            constraints="静音、省电",
        ),
        c(
            "只要防滑的，码数要四二",
            "补充筛选条件",
            ("挑双工鞋",),
            category="工鞋",
            constraints="防滑、42码",
        ),
    ],
    "scene_solution": [
        c("新猫到家要备哪些东西", "跨品类清单", scene="养猫"),
        c("第一次滑雪装备怎么凑齐", "活动方案", scene="滑雪"),
        c("办公室午睡需要些什么", "场景方案", scene="办公室午睡"),
        c("给爷爷选份寿礼", "开放送礼", scene="爷爷生日"),
        c(
            "预算三百",
            "补充场景预算",
            ("宿舍开学买些什么",),
            scene="宿舍开学",
            max_price=300,
        ),
    ],
    "open_explore": [
        c("随便逛逛有啥新奇玩意", "开放探索"),
        c("最近大家都在买啥", "热门探索"),
        c("给我点购物灵感", "没有确定品类"),
        c("有什么新品值得入手", "开放探索"),
        c("不看鞋了，随便看看别的", "终止旧选品", ("看看凉鞋",), switch=True),
    ],
    "cart_service": [
        c("车里都装了些什么", "只读购物车", action="view"),
        c(
            "第二款加购物车，两件",
            "序号和数量",
            ("选几款鼠标",),
            action="add",
            index=2,
            quantity=2,
        ),
        c("把购物车里的杯垫拿掉", "删除车内商品", action="remove", product="杯垫"),
        c(
            "购物车的毛巾留三条",
            "修改已有数量",
            action="update",
            product="毛巾",
            quantity=3,
        ),
        c(
            "那就先别勾了",
            "取消选择并非删除",
            ("购物车里有肥皂吗",),
            action="deselect",
            product="肥皂",
        ),
        c(
            "第一个不要，把第三款加购",
            "排除第一项",
            ("看看雨衣",),
            action="add",
            index=3,
        ),
        c("先别加了", "否定操作", ("我想把洗衣液加购物车",), action="none"),
    ],
    "order_service": [
        c("上周买的书发货了没", "查询配送", action="track", product="书"),
        c("查一下待付款的单子", "只读订单", action="view"),
        c("现在提交订单", "明确结算", action="checkout"),
        c("昨天那笔订单帮我撤掉", "撤销订单", action="cancel"),
        c(
            "到哪儿了",
            "承接物流追问",
            ("查一下运动服的快递",),
            action="track",
            product="运动服",
        ),
    ],
    "coupon_service": [
        c("手头有哪些券还能用", "查券", action="view"),
        c("这张券哪天失效", "优惠期限", ("看看我领过的券",)),
        c("最近满减怎么算", "折扣规则"),
        c("领一下新人券", "领券", action="claim"),
        c("店里在搞什么活动", "活动咨询"),
    ],
    "review_service": [
        c("看看买家晒的实物图", "晒单查询", action="view"),
        c("第一件差评都说啥", "查评论", ("找几款雨伞",), index=1, action="view"),
        c("给这次购买写条好评", "发表评价", action="review"),
        c("买过的人怎么评价这件大衣", "已有口碑", product="大衣"),
        c("看看最近的追评", "评价查询", action="view"),
    ],
    "after_sales_service": [
        c("包装破了能换货么", "换货咨询"),
        c("怎么补开电子发票", "发票咨询"),
        c("退款的钱几天到账", "退款进度"),
        c("寄回去运费谁付", "售后补问", ("我想退掉杯子",), product="杯子"),
        c("收到的少了一件怎么办", "少发售后"),
    ],
    "account_service": [
        c("我要改收货人的电话", "账户资料"),
        c("常用地址有哪些", "地址查询", action="view"),
        c("怎么更换头像", "个人信息"),
        c("把公司设为默认收货地址", "地址维护"),
        c("账号昵称怎么换", "资料修改"),
    ],
    "navigation_service": [
        c("带我去购物车页面", "跳转而非操作", page="购物车"),
        c("打开订单列表页", "只导航", page="订单"),
        c("回商城首页", "页面跳转", page="首页"),
        c("跳到我的优惠券页面", "仅打开页面", page="优惠券"),
        c("去个人中心", "页面跳转", page="个人中心"),
    ],
    "chitchat": [
        c("今天辛苦你啦", "致谢"),
        c("早呀小助手", "打招呼"),
        c("回头见啦", "告别"),
        c("很高兴见到你", "寒暄"),
        c("谢谢，已经解决啦", "结束旧任务", ("帮我查物流",), switch=True),
    ],
    "unsupported": [
        c("算一下微积分作业", "非购物任务"),
        c("帮我预约网约车", "外部出行"),
        c("播首摇滚乐", "外部媒体"),
        c("查查明天会不会下雨", "天气查询"),
        c("替我订一间酒店", "外部预订"),
    ],
}

CASES = tuple(
    Case(history, query, reason, intent, slots, keep)
    for intent, rows in GROUPS.items()
    for query, reason, history, keep, slots in rows
)
FAQ = (
    Case(
        (),
        "你能做什么",
        "固定能力说明",
        "chitchat",
        {},
        0,
        "我可以帮你选商品、比较款式、看购物车和查订单，也可以上传图片找相似商品。",
    ),
    Case(
        (),
        "怎么以图搜商品",
        "固定使用说明",
        "navigation_service",
        {},
        0,
        "在聊天里上传商品图片，再告诉我“找相似款”即可。",
    ),
)
