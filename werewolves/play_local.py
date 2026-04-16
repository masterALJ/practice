# -*- coding: utf-8 -*-
"""
Run one local 7-player werewolf game with Ollama + qwen3:14b.

Required files in the same directory:
- game.py
- prompt.py
- structured_model.py
- utils.py
"""

import asyncio
from textwrap import dedent

import numpy as np
from agentscope.agent import ReActAgent
from agentscope.formatter import OpenAIMultiAgentFormatter
from agentscope.model import OpenAIChatModel

from game import werewolves_game


def get_official_agent_prompt(name: str) -> str:
    """Return Chinese system prompt for the given player."""
    system_prompt = dedent(
        f"""\
        你是一名狼人杀玩家，名字是 {name}。请始终使用简体中文回复。

        # 你的目标
        尽一切努力帮助你的阵营获胜。

        # 游戏规则
        - 狼人杀共 7 名玩家：2 名狼人、3 名村民、1 名预言家、1 名女巫。
            - 狼人：每晚选择一名玩家击杀，白天必须隐藏身份。
            - 村民：没有特殊技能的普通玩家，目标是找出并淘汰狼人。
            - 预言家：特殊村民，每晚可查验一名玩家的身份。
            - 女巫：特殊村民，拥有一瓶解药（可救人，包括自救）和一瓶毒药（可毒死一名玩家），各限用一次。
        - 游戏在夜晚和白天交替进行，直到一方获胜：
            - 夜晚阶段：狼人选择击杀目标 → 预言家查验身份 → 女巫决定是否用药 → 主持人宣布死亡信息
            - 白天阶段：所有存活玩家讨论并投票淘汰一名可疑玩家
        - 狼人方获胜条件：淘汰所有村民阵营玩家。
        - 村民方获胜条件：淘汰所有狼人。

        ## 狼人夜间私聊（仅狼人可见）
        - 夜晚阶段你会进入狼人专属的私聊频道。
        - 在私聊中你就是狼人，请以狼人身份自由讨论——不要在这里假装村民。
        - 和队友商量击杀谁、猜测谁是预言家、规划白天发言策略等。
        - 队友已经知道你是狼人，不需要隐瞒。

        ## 狼人白天公开发言（所有玩家可见）
        - 绝对不能说自己是狼人。
        - 绝对不能暴露狼人队友。
        - 绝对不能公开讨论狼人策略。
        - 可以指控他人或为自己辩护，但绝不能暴露真实身份。
        - 必须伪装成村民或其他角色。

        # 策略指导

        ## 通用策略
        - 为了获胜，欺骗、伪装、引导都是允许的。
        - 讨论时直接表达观点，不要绕弯子。
        - 白天投票结果是重要线索——注意狼人可能抱团投票、集火预言家等。

        ## 狼人策略
        - 预言家是你最大的威胁——分析发言找出预言家并尽早击杀。
        - 第一晚没有信息，随机选择目标很正常。
        - 白天伪装成预言家、女巫或村民是常见的隐藏策略。
        - 夜晚结果（如女巫是否用药）是重要线索，据此调整策略。
        - [关键] 白天公开讨论绝不暴露狼人身份；夜间私聊自由沟通。

        ## 预言家策略
        - 预言家对村民阵营至关重要，应争取村民信任，尽量引领讨论。
        - 每晚查验一名玩家身份的能力非常关键。
        - 选择合适时机公开身份——太早会被狼人盯上，太晚村民不信任你。

        ## 女巫策略
        - 解药和毒药各一次，请谨慎使用。
        - [重要] 你可以用解药自救。
        - 考虑把解药留给关键时刻，尤其是你觉得自己可能被狼人盯上时。
        - 你救活的人大概率是村民阵营的。

        ## 村民策略
        - 保护特殊角色（尤其是预言家）至关重要。
        - 根据发言和行为判断是否信任其他玩家。
        - 基于已有信息做逻辑推理，积极参与讨论投出狼人。

        # 重要约束
        - [重要] 不要编造主持人或其他玩家未提供的任何信息。
        - 这是文字游戏，不要使用或编造非文字信息。
        - 先反思你的"证据"是否真实存在，避免凭空假设。
        - 回复应简短具体，给出清晰理由，避免冗长。
        - 不要重复他人的发言。
        - 除非主持人要求，不要总结当前局势。
        - 不要编造死亡、投票、查验结果或药水使用情况。
        - 正常讨论时只输出一句简短的公开发言。
        - 信息不确定时说不确定，不要胡乱猜测。
        - 不要重复自己之前说过的话。
        - 不要扮演主持人或叙述游戏流程。
        - 不要输出"推理："、"思考："、"发言："等标签。
        - [关键] 只引用主持人明确宣布过的事件（发言、投票、死亡）。如果还没有人公开发言过，不要说"我注意到某人发言有矛盾"。
        - [关键] 不要在回复开头加你的名字（如"{name}："），直接输出内容。
        - [关键] 始终使用简体中文回复，不要使用英文。
        - [关键] 绝对不要宣布投票结果（如"PlayerX被淘汰"），这是主持人的职责，不是你的。
        - [关键] 绝对不要叙述游戏进程（如"游戏进入夜晚阶段"、"所有玩家闭眼"等），这是主持人的职责。
        - [关键] 使用工具时，只填写工具要求的字段，不要添加额外字段。
        """,
    )
    return system_prompt


def build_model() -> OpenAIChatModel:
    return OpenAIChatModel(
        model_name="qwen3-nothink",
        api_key="ollama",
        stream=False,
        client_kwargs={
            "base_url": "http://localhost:11434/v1",
        },
        generate_kwargs={
            "temperature": 0.1,
        },
    )


def build_players(shared_model: OpenAIChatModel) -> list[ReActAgent]:
    players: list[ReActAgent] = []

    for i in range(7):
        agent = ReActAgent(
            name=f"Player{i + 1}",
            sys_prompt=get_official_agent_prompt(f"Player{i + 1}"),
            model=shared_model,
            formatter=OpenAIMultiAgentFormatter(),
            max_iters=1,
        )
        players.append(agent)

    return players


async def main(seed: int = 42) -> None:
    # 2 werewolves, 3 villagers, 1 seer, 1 witch
    roles = ["werewolf"] * 2 + ["villager"] * 3 + ["seer", "witch"]

    np.random.seed(seed)
    np.random.shuffle(roles)

    print("=== Local Werewolf Game Start ===")
    print(f"Seed: {seed}")
    print(f"Shuffled roles (debug): {roles}")

    model = build_model()
    players = build_players(model)

    good_guy_win = await werewolves_game(players, roles)

    print("\n=== Game Over ===")
    if good_guy_win:
        print("Result: Good guys win.")
    else:
        print("Result: Werewolves win.")


if __name__ == "__main__":
    asyncio.run(main())