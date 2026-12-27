"""从默认配置加载导航和帮助技能，使用与工具相同的注册协议。"""

from app.agent.tools.base import Definition, NoArgs
from app.core.settings import defaults


def skill(message, label, target):
    """将文案与页面目标绑定为无参技能，返回供客户端处理的导航动作。"""

    def navigate(account, files, args):
        return dict(
            message=message, action=dict(name="navigate", target=target, label=label)
        )

    return Definition(NoArgs, navigate, False)


SKILLS = {name: skill(*spec) for name, spec in defaults["skills"].items()}
