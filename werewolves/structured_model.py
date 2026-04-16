# -*- coding: utf-8 -*-
# flake8: noqa: E501
"""The structured output models used in the werewolf game."""
from typing import Literal

from pydantic import BaseModel, Field
from agentscope.agent import AgentBase


class DiscussionModel(BaseModel):
    """狼人讨论输出格式。"""

    reach_agreement: bool = Field(
        description="是否已经达成一致",
    )


class PublicDiscussionModel(BaseModel):
    """公开讨论输出格式（含私密推理）。"""

    reasoning: str = Field(
        description=(
            "你的私密推理和分析，不会展示给其他玩家。"
            "你可以在此自由分析策略、判断其他玩家行为、规划下一步行动。"
        ),
    )

    statement: str = Field(
        description=(
            "你的公开发言，所有玩家都能看到。"
            "注意不要泄露敏感信息（如狼人不要暴露身份）。"
            "发言应有策略性，帮助你的阵营获胜。"
        ),
    )


def get_vote_model(agents: list[AgentBase]) -> type[BaseModel]:
    """根据存活玩家生成投票模型。"""

    class VoteModel(BaseModel):
        """投票输出格式。"""

        vote: Literal[tuple(_.name for _ in agents)] = Field(  # type: ignore
            description="你要投票淘汰的玩家名字",
        )

    return VoteModel


class WitchResurrectModel(BaseModel):
    """女巫解药输出格式。"""

    resurrect: bool = Field(
        description="是否使用解药救活该玩家",
    )


def get_poison_model(agents: list[AgentBase]) -> type[BaseModel]:
    """根据存活玩家生成毒药模型。"""

    class WitchPoisonModel(BaseModel):
        """女巫毒药输出格式。"""

        poison: bool = Field(
            description="是否使用毒药",
        )
        name: Literal[  # type: ignore
            tuple(_.name for _ in agents)
        ] | None = Field(
            description="你要毒死的玩家名字，如果不使用毒药则留空",
            default=None,
        )

    return WitchPoisonModel


def get_seer_model(agents: list[AgentBase]) -> type[BaseModel]:
    """根据存活玩家生成预言家查验模型。"""

    class SeerModel(BaseModel):
        """预言家查验输出格式。"""

        name: Literal[tuple(_.name for _ in agents)] = Field(  # type: ignore
            description="你要查验身份的玩家名字",
        )

    return SeerModel
