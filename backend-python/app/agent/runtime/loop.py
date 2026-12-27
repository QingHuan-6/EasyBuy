"""驱动模型生成、工具执行和结果回填，直到得到最终回答或达到轮次上限。"""

import asyncio
import json

from .events import call


async def run_loop(agent, messages):
    """运行一次完整请求，每次请求模型计为一轮。

    同一实例不能并发运行。每轮只接受回答文本或一批工具动作。
    模型提出工具请求后，工具结果作为后续轮次的上下文。超过 max_turns 时抛出 RuntimeError。
    """
    s = agent.state
    if s.running:
        raise RuntimeError("Agent already running")
    agent.guard()
    s.running = True
    agent.task = asyncio.current_task()
    s.messages.extend(messages)
    try:
        await agent.emit("agent_start")
        for s.turn in range(1, agent.max_turns + 1):
            agent.guard()
            while s.steering:
                s.messages.append(dict(role="user", content=s.steering.popleft()))
            await agent.emit("turn_start")
            # 传给钩子的是消息列表的浅拷贝，列表内的消息对象仍与历史记录共享。
            context = await call(agent.transform, list(s.messages))
            messages = await call(agent.convert, context)
            actions = []
            text = ""
            await agent.emit("message_start")
            async for part in agent.stream(messages):
                agent.guard()
                if isinstance(part, str):
                    text += part
                    await agent.emit("message_update", delta=part)
                elif isinstance(part, dict):
                    actions.append(part)
                else:
                    raise ValueError("invalid stream part")
            # 混合输出无法明确区分回答和待执行动作，拒绝执行这批工具。
            if actions and text:
                raise ValueError("mixed protocol")
            s.messages.append(
                dict(
                    role="assistant",
                    content=text
                    or json.dumps(
                        actions[0] if len(actions) == 1 else actions,
                        ensure_ascii=False,
                    ),
                )
            )
            # 此事件只标记本轮模型输出结束。工具执行及其耗时发生在它之后。
            await agent.emit("message_end", content=text, actions=actions)
            # 生成期间若收到新的优先指令，保留模型输出记录，跳过尚未执行的旧动作。
            if actions and not s.steering:
                s.messages.extend(await agent.batch(actions))
            await agent.emit("turn_end")
            if s.steering or actions:
                continue
            # 普通追问等到工具链结束后再转入下一轮，仍计入本次执行的轮次预算。
            if s.pending:
                s.steering.extend(s.pending)
                s.pending.clear()
                continue
            return text
        raise RuntimeError("Agent step limit")
    finally:
        agent.task = None
        s.running = False
        # canceled 反映显式停止标记，外部任务取消由会话层另行记录。
        await agent.emit("agent_end", canceled=s.stopped.is_set())
