"""按优先级合并本地、数据库和远程提示词。"""

from app.core.settings import defaults
from app.store.mysql import db


def prompt_map():
    """先读取默认值，按版本升序覆盖同名的生效记录，最后应用远程配置。"""
    data = {
        k.removeprefix("agent.prompt."): v["content"]
        for k, v in defaults["prompts"].items()
    }
    with db() as d:
        for r in d.all(
            "select prompt_key,content from agent_prompts where status in ('active','published') order by version"
        ):
            data[r["prompt_key"].removeprefix("agent.prompt.")] = r["content"]
    from app.configcenter.configuration import remote_prompts

    return dict(data, **remote_prompts)


NEED_SUMMARY = """你是电商导购的需求理解摘要器。根据用户问题和已识别意图，输出给用户看的需求理解摘要。
要求：
- 只输出一段中文，50-90字。
- 概括用户想买什么、核心偏好、预算/场景/功能/外观/风险等约束。
- 不输出内部意图名、模型思考、工具名、JSON 或列表。
- 不编造用户没有表达或上下文没有提供的信息。"""
