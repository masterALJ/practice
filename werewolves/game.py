# -*- coding: utf-8 -*-
# flake8: noqa: E501
# pylint: disable=too-many-branches, too-many-statements, no-name-in-module, W0707
"""A werewolf game implemented by AgentScope - stable public-output version."""

import asyncio
import random

from utils import (
    majority_vote,
    names_to_str,
    EchoAgent,
    MAX_GAME_ROUND,
    MAX_DISCUSSION_ROUND,
    Players,
)
from structured_model import (
    DiscussionModel,
    get_vote_model,
    get_poison_model,
    WitchResurrectModel,
    get_seer_model,
)
# 如果你想切回英文，把下面这行改成 EnglishPrompts
from prompt import ChinesePrompts as Prompts

from agentscope.agent import ReActAgent
from agentscope.message import Msg
from agentscope.pipeline import (
    MsgHub,
    fanout_pipeline,
)


class BadGuyException(Exception):
    ...


moderator = EchoAgent()


def _safe_content(response: Msg) -> str:
    """Safely convert agent response content to plain text.

    Strips self-name prefixes (English/Chinese colon) and tool-call JSON
    that the model sometimes leaks into text output.
    """
    content = response.content
    if content is None:
        return ""
    if not isinstance(content, str):
        content = str(content)
    content = content.strip()
    name = response.name
    if name:
        for sep in (":", "："):
            if content.startswith(f"{name}{sep}"):
                content = content[len(name) + len(sep):].strip()
    return content


async def werewolves_game(agents: list[ReActAgent], roles) -> bool:
    """The main entry of the werewolf game - 7 Player Version.

    Args:
        agents (`list[ReActAgent]`):
            A list of 7 agents.
    """
    assert (
        len(agents) == 7
    ), "The 7-player werewolf game needs exactly 7 players."

    # Init the players' status
    players = Players()

    # If the witch has healing and poison potion
    healing, poison = True, True

    # If it's the first day, the dead can leave a message
    first_day = True

    # Broadcast the game begin message
    async with MsgHub(participants=agents) as greeting_hub:
        await greeting_hub.broadcast(
            await moderator(
                Prompts.to_all_new_game.format(names_to_str(agents)),
            ),
        )

    # Assign roles to the agents - 2 werewolves, 3 villagers, 1 seer, 1 witch
    for agent, role in zip(agents, roles):
        await agent.observe(
            await moderator(
                f"[{agent.name} ONLY] {agent.name}, 你的身份是 {role}。",
            ),
        )
        players.add_player(agent, role)

    # Printing the roles
    players.print_roles()

    # GAME BEGIN!
    for _ in range(MAX_GAME_ROUND):
        async with MsgHub(
            participants=players.current_alive,
            enable_auto_broadcast=False,  # manual broadcast only
            name="alive_players",
        ) as alive_players_hub:
            # Night phase
            await alive_players_hub.broadcast(
                await moderator(Prompts.to_all_night),
            )
            killed_player, poisoned_player = None, None

            try:
                # Werewolves discuss
                async with MsgHub(
                    players.werewolves,
                    enable_auto_broadcast=True,
                    announcement=await moderator(
                        Prompts.to_wolves_discussion.format(
                            names_to_str(players.werewolves),
                            names_to_str(players.current_alive),
                        ),
                    ),
                    name="werewolves",
                ) as werewolves_hub:
                    n_werewolves = len(players.werewolves)
                    for _ in range(1, MAX_DISCUSSION_ROUND * n_werewolves + 1):
                        res = await players.werewolves[_ % n_werewolves](
                            structured_model=DiscussionModel,
                        )
                        if _ % n_werewolves == 0 and (
                            res.metadata or {}
                        ).get("reach_agreement"):
                            break

                    # Werewolves vote
                    werewolves_hub.set_auto_broadcast(False)
                    msgs_vote = await fanout_pipeline(
                        players.werewolves,
                        msg=await moderator(content=Prompts.to_wolves_vote),
                        structured_model=get_vote_model(players.current_alive),
                        enable_gather=False,
                    )
                    raw_votes = [(_.metadata or {}).get("vote") for _ in msgs_vote]
                    killed_player, votes = majority_vote(raw_votes)
                    if killed_player is None:
                        killed_player = random.choice(players.current_alive).name
                        votes = f"(all votes invalid, random pick: {killed_player})"
                    await werewolves_hub.broadcast(
                        [
                            *msgs_vote,
                            await moderator(
                                Prompts.to_wolves_res.format(
                                    votes,
                                    killed_player,
                                ),
                            ),
                        ],
                    )
            except Exception as e:
                raise BadGuyException(
                    f"Werewolves failed to make a decision: {e}",
                ) from e

            # Witch's turn
            await alive_players_hub.broadcast(
                await moderator(Prompts.to_all_witch_turn),
            )
            msg_witch_poison = None
            for agent in players.witch:
                msg_witch_resurrect = None

                # Witch can heal herself (self-rescue allowed)
                if healing and killed_player:
                    msg_witch_resurrect = await agent(
                        await moderator(
                            Prompts.to_witch_resurrect.format(
                                witch_name=agent.name,
                                dead_name=killed_player,
                            ),
                        ),
                        structured_model=WitchResurrectModel,
                    )
                    if (msg_witch_resurrect.metadata or {}).get("resurrect"):
                        killed_player = None
                        healing = False

                # Has poison potion and hasn't used healing this round
                if poison and not (
                    msg_witch_resurrect
                    and (msg_witch_resurrect.metadata or {}).get("resurrect")
                ):
                    msg_witch_poison = await agent(
                        await moderator(
                            Prompts.to_witch_poison.format(
                                witch_name=agent.name,
                            ),
                        ),
                        structured_model=get_poison_model(
                            players.current_alive,
                        ),
                    )
                    if (msg_witch_poison.metadata or {}).get("poison"):
                        poisoned_player = (msg_witch_poison.metadata or {}).get("name")
                        poison = False

            # Seer's turn
            await alive_players_hub.broadcast(
                await moderator(Prompts.to_all_seer_turn),
            )
            for agent in players.seer:
                msg_seer = await agent(
                    await moderator(
                        Prompts.to_seer.format(
                            agent.name,
                            names_to_str(players.current_alive),
                        ),
                    ),
                    structured_model=get_seer_model(players.current_alive),
                )
                if (msg_seer.metadata or {}).get("name"):
                    player = msg_seer.metadata["name"]
                    await agent.observe(
                        await moderator(
                            Prompts.to_seer_result.format(
                                agent_name=player,
                                role=players.name_to_role[player],
                            ),
                        ),
                    )

            # Update alive players
            dead_tonight = [killed_player, poisoned_player]
            players.update_players(dead_tonight)

            # Day phase
            dead_names = [_ for _ in dead_tonight if _]
            if dead_names:
                await alive_players_hub.broadcast(
                    await moderator(
                        Prompts.to_all_day.format(
                            names_to_str(dead_names),
                        ),
                    ),
                )

                # The killed player leaves a last message only on first day
                if killed_player and first_day:
                    prompt_msg = await moderator(
                        Prompts.to_dead_player.format(killed_player),
                    )
                    await alive_players_hub.broadcast(prompt_msg)

                    dead_agent = players.name_to_agent[killed_player]
                    last_words_response = await dead_agent(prompt_msg)

                    public_last_msg = Msg(
                        name=dead_agent.name,
                        content=_safe_content(last_words_response),
                        role="assistant",
                    )
                    await alive_players_hub.broadcast(public_last_msg)
            else:
                await alive_players_hub.broadcast(
                    await moderator(Prompts.to_all_peace),
                )

            # Check winning after night
            res = players.check_winning()
            if res:
                async with MsgHub(players.all_players) as all_players_hub:
                    res_msg = await moderator(res)
                    await all_players_hub.broadcast(res_msg)
                break

            # Discussion
            await alive_players_hub.broadcast(
                await moderator(
                    Prompts.to_all_discuss.format(
                        names=names_to_str(players.current_alive),
                    ),
                ),
            )

            # All alive players speak in parallel, then broadcast together
            responses = await asyncio.gather(
                *[player() for player in players.current_alive],
            )
            public_msgs = [
                Msg(
                    name=player.name,
                    content=_safe_content(response),
                    role="assistant",
                )
                for player, response in zip(
                    players.current_alive, responses,
                )
            ]
            await alive_players_hub.broadcast(public_msgs)

            # Voting
            msgs_vote = await fanout_pipeline(
                players.current_alive,
                await moderator(
                    Prompts.to_all_vote.format(
                        names_to_str(players.current_alive),
                    ),
                ),
                structured_model=get_vote_model(players.current_alive),
                enable_gather=False,
            )
            raw_votes = [(_.metadata or {}).get("vote") for _ in msgs_vote]
            voted_player, votes = majority_vote(raw_votes)
            # voted_player may be None if all votes invalid — no one gets eliminated

            # Broadcast the voting messages together to avoid influencing each other
            voting_msgs = [
                *msgs_vote,
                await moderator(
                    Prompts.to_all_res.format(votes, voted_player),
                ),
            ]

            # Leave a message if voted out
            if voted_player:
                prompt_msg = await moderator(
                    Prompts.to_dead_player.format(voted_player),
                )

                dead_agent = players.name_to_agent[voted_player]
                last_words_response = await dead_agent(prompt_msg)

                public_last_msg = Msg(
                    name=dead_agent.name,
                    content=_safe_content(last_words_response),
                    role="assistant",
                )

                voting_msgs.extend([prompt_msg, public_last_msg])

            await alive_players_hub.broadcast(voting_msgs)

            # Update alive players
            dead_today = [voted_player]
            players.update_players(dead_today)

            # Check winning after vote
            res = players.check_winning()
            if res:
                async with MsgHub(players.all_players) as all_players_hub:
                    res_msg = await moderator(res)
                    await all_players_hub.broadcast(res_msg)
                break

        # The day ends
        first_day = False

    alive_wolves = players.werewolves
    good_guy_win = len(alive_wolves) == 0
    return good_guy_win