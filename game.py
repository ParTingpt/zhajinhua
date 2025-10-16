import random
from copy import deepcopy
from dataclasses import dataclass
from enum import IntEnum
from typing import Dict, List, Optional, Tuple


SUITS = ["S", "H", "D", "C"]  # Spades, Hearts, Diamonds, Clubs
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]


class HandRank(IntEnum):
    THREE_OF_A_KIND = 6  # 豹子
    STRAIGHT_FLUSH = 5   # 顺金
    FLUSH = 4            # 同花
    STRAIGHT = 3         # 顺子
    PAIR = 2             # 对子
    HIGH_CARD = 1        # 单张


@dataclass(frozen=True)
class Card:
    suit: str
    rank: str

    def rank_value(self) -> int:
        return RANKS.index(self.rank)


def build_deck() -> List[Card]:
    return [Card(suit=s, rank=r) for s in SUITS for r in RANKS]


STARTING_CHIPS = 100
ANTE = 2
MINIMUM_RAISE = 5
MAX_SWAPS_PER_ROUND = 1
HAND_NAME = {
    HandRank.THREE_OF_A_KIND: "豹子",
    HandRank.STRAIGHT_FLUSH: "顺金",
    HandRank.FLUSH: "同花",
    HandRank.STRAIGHT: "顺子",
    HandRank.PAIR: "对子",
    HandRank.HIGH_CARD: "单张",
}


def evaluate_hand(hand: List[Card]) -> Tuple[HandRank, List[int]]:
    ranks = sorted((card.rank_value() for card in hand), reverse=True)
    suits = {card.suit for card in hand}
    rank_counts = {}
    for value in ranks:
        rank_counts[value] = rank_counts.get(value, 0) + 1

    is_flush = len(suits) == 1
    is_straight, straight_values = _is_straight(ranks)

    if 3 in rank_counts.values():
        return HandRank.THREE_OF_A_KIND, _kick_values(rank_counts)
    if is_straight and is_flush:
        return HandRank.STRAIGHT_FLUSH, straight_values
    if is_flush:
        return HandRank.FLUSH, ranks
    if is_straight:
        return HandRank.STRAIGHT, straight_values
    if 2 in rank_counts.values():
        return HandRank.PAIR, _kick_values(rank_counts)
    return HandRank.HIGH_CARD, ranks


def _is_straight(ranks: List[int]) -> Tuple[bool, List[int]]:
    unique = sorted(set(ranks), reverse=True)
    if len(unique) != 3:
        return False, ranks

    high = unique[0]
    if unique == list(range(high, high - 3, -1)):
        return True, unique

    # Handle the special case A,2,3 which is the smallest straight
    if set(unique) == {RANKS.index("A"), RANKS.index("2"), RANKS.index("3")}:
        # Represent A23 as lowest straight
        return True, [RANKS.index("3"), RANKS.index("2"), RANKS.index("A")]

    return False, ranks


def _kick_values(rank_counts: dict) -> List[int]:
    # Order by occurrence count first, then rank value descending
    paired = sorted(rank_counts.items(), key=lambda item: (-item[1], -item[0]))
    ordered = []
    for value, _count in paired:
        occurrences = rank_counts[value]
        ordered.extend([value] * occurrences)
    return ordered


def compare_hands(hand_a: List[Card], hand_b: List[Card]) -> int:
    rank_a, kick_a = evaluate_hand(hand_a)
    rank_b, kick_b = evaluate_hand(hand_b)

    if rank_a != rank_b:
        return -1 if rank_a.value > rank_b.value else 1

    for a, b in zip(kick_a, kick_b):
        if a != b:
            return -1 if a > b else 1

    return 0


def serialize_hand(hand: List[Card]) -> List[dict]:
    return [{"suit": card.suit, "rank": card.rank} for card in hand]


def to_cards(cards: List[Dict[str, str]]) -> List[Card]:
    return [Card(**card) for card in cards]


def create_game_state(
    player_names: List[str],
    human_index: int = 0,
    mode: str = "ai",
) -> dict:
    state = {
        "players": [],
        "pot": 0,
        "current_bet": 0,
        "minimum_raise": MINIMUM_RAISE,
        "stage": "initializing",
        "log": [],
        "winner": None,
        "human_index": human_index,
        "deck": [],
        "round": 0,
        "last_result": None,
        "mode": mode,
        "pending_showdown": False,
        "next_round_available": False,
        "round_reset": False,
    }

    for index, name in enumerate(player_names):
        state["players"].append(
            {
                "name": name,
                "default_name": name,
                "cards": [],
                "chips": STARTING_CHIPS,
                "current_bet": 0,
                "folded": False,
                "revealed": False,
                "is_human": index == human_index,
                "swapped": False,
                "swap_count": 0,
                "all_in": False,
                "controller_id": None,
                "controller_name": None,
            }
        )

    start_new_round(state, reset_log=True)
    return state


def add_log(state: dict, message: str) -> None:
    state.setdefault("log", []).append({"message": message})


def commit_chips(state: dict, player: dict, amount: int) -> int:
    actual = max(0, min(amount, player["chips"]))
    player["chips"] -= actual
    player["current_bet"] += actual
    state["pot"] += actual
    if player["chips"] == 0 and actual > 0:
        player["all_in"] = True
    return actual


def draw_card(state: dict) -> Optional[Card]:
    deck: List[Card] = state.get("deck", [])
    if deck:
        return deck.pop()
    return None


def start_new_round(state: dict, *, reset_log: bool = False) -> None:
    state["deck"] = build_deck()
    random.shuffle(state["deck"])
    if reset_log:
        state["log"] = []
    state["round"] = state.get("round", 0) + 1
    state["pot"] = 0
    state["current_bet"] = 0
    state["winner"] = None
    state["stage"] = "playing"
    state["next_round_available"] = False
    state["round_reset"] = False
    state["pending_showdown"] = False

    add_log(state, f"—— 第 {state['round']} 局 ——")

    for player in state["players"]:
        player["cards"] = []
        player["current_bet"] = 0
        player["folded"] = False
        player["revealed"] = False
        player["swapped"] = False
        player["swap_count"] = 0
        player["all_in"] = False
        player["is_human"] = bool(player.get("controller_id"))

        if player["chips"] <= 0:
            player["folded"] = True
            add_log(state, f"{player['name']} 已无筹码，本局无法参战")
            continue

        hand = [draw_card(state) for _ in range(3)]
        player["cards"] = serialize_hand([card for card in hand if card])
        ante = min(ANTE, player["chips"])
        committed = commit_chips(state, player, ante)
        state["current_bet"] = max(state["current_bet"], player["current_bet"])
        if committed > 0:
            add_log(state, f"{player['name']} 支付底注 {committed}")
        else:
            add_log(state, f"{player['name']} 已全押，无法再投入底注")

    if state["current_bet"] == 0:
        # 所有人都没有筹码，游戏立即结束
        finalize_game(state, "无人有筹码可用")


def process_player_action(
    state: dict,
    action: str,
    amount: Optional[int] = None,
    actor_index: Optional[int] = None,
) -> None:
    if state["stage"] != "playing":
        return

    if actor_index is None:
        actor_index = state["human_index"]

    if actor_index < 0 or actor_index >= len(state["players"]):
        return

    actor = state["players"][actor_index]

    if actor["folded"] or actor["chips"] < 0:
        return

    difference = state["current_bet"] - actor["current_bet"]

    if action == "bet":
        if difference > 0:
            committed = commit_chips(state, actor, difference)
            if committed > 0:
                add_log(state, f"{actor['name']} 跟注 {committed}")
            if committed < difference:
                add_log(state, f"{actor['name']} 筹码不足，全押 {committed}")
        else:
            raise_amount = amount if (amount and amount > 0) else state["minimum_raise"]
            committed = commit_chips(state, actor, raise_amount)
            if committed > 0:
                state["current_bet"] = max(state["current_bet"], actor["current_bet"])
                add_log(state, f"{actor['name']} 加注 {committed}")
            else:
                add_log(state, f"{actor['name']} 无法加注，筹码不足")
    elif action == "fold":
        actor["folded"] = True
        actor["all_in"] = False
        actor["revealed"] = False
        add_log(state, f"{actor['name']} 弃牌")

        remaining_real = any(
            other.get("controller_id") and not other["folded"]
            for other in state["players"]
        )

        if not remaining_real:
            for other in state["players"]:
                if not other["folded"]:
                    other["revealed"] = True
            finalize_game(state, "玩家弃牌，电脑自动亮牌")
            return
    elif action == "all_in":
        total_committed = 0
        if difference > 0:
            covered = commit_chips(state, actor, difference)
            total_committed += covered
            if covered < difference:
                add_log(state, f"{actor['name']} 全押但仍少于当前注，投入 {covered}")
        remaining = actor["chips"]
        if remaining > 0:
            total_committed += commit_chips(state, actor, remaining)
        state["current_bet"] = max(state["current_bet"], actor["current_bet"])
        if total_committed > 0:
            add_log(state, f"{actor['name']} 全押，共投入 {total_committed}")
        else:
            add_log(state, f"{actor['name']} 尝试全押但没有可用筹码")
        actor["all_in"] = True
        state["pending_showdown"] = True
    elif action == "reveal":
        actor["revealed"] = True
        add_log(state, f"{actor['name']} 亮牌")
        finalize_game(state, "亮牌比牌")
        return
    else:
        raise ValueError(f"Unknown action: {action}")

    if state["stage"] == "playing":
        process_ai_turns(state)
        resolve_after_action(state)
        if state.get("pending_showdown"):
            if _ready_for_showdown(state):
                for player in state["players"]:
                    if not player["folded"]:
                        player["revealed"] = True
                finalize_game(state, "玩家全押亮牌")
                state["pending_showdown"] = False
        auto_advance(state)


def process_ai_turns(state: dict) -> None:
    for index, player in enumerate(state["players"]):
        if state["stage"] != "playing":
            break
        if state.pop("round_reset", False):
            break
        if player["folded"] or player.get("controller_id") is not None:
            continue
        if player["chips"] <= 0 and state["current_bet"] > player["current_bet"]:
            # 已经全押，无需动作
            continue

        difference = state["current_bet"] - player["current_bet"]
        cards = to_cards(player["cards"])
        rank, values = evaluate_hand(cards)

        if difference > 0:
            willing = rank >= HandRank.PAIR or (values and values[0] >= RANKS.index("Q"))
            if willing and player["chips"] > 0:
                committed = commit_chips(state, player, difference)
                if committed > 0:
                    add_log(state, f"{player['name']} 跟注 {committed}")
                if committed < difference:
                    add_log(state, f"{player['name']} 筹码不足，全押 {committed}")
            else:
                player["folded"] = True
                add_log(state, f"{player['name']} 弃牌")
        else:
            if state.get("pending_showdown"):
                continue

            swapped = False
            if not player.get("swapped"):
                swapped = ai_consider_swap(state, player, cards, rank, values)
                if swapped:
                    cards = to_cards(player["cards"])
                    rank, values = evaluate_hand(cards)

            raise_amount = 0
            if player["chips"] > 0 and rank >= HandRank.FLUSH:
                raise_amount = min(state["minimum_raise"], player["chips"])
            if raise_amount > 0:
                committed = commit_chips(state, player, raise_amount)
                state["current_bet"] = max(state["current_bet"], player["current_bet"])
                if committed >= raise_amount:
                    add_log(state, f"{player['name']} 加注 {committed}")
                else:
                    add_log(state, f"{player['name']} 筹码不足，全押 {committed}")

        resolve_after_action(state)
        if state.pop("round_reset", False):
            break
        if state.get("pending_showdown") and _ready_for_showdown(state):
            for other in state["players"]:
                if not other["folded"]:
                    other["revealed"] = True
            finalize_game(state, "玩家全押亮牌")
            state["pending_showdown"] = False
            break


def auto_advance(state: dict) -> None:
    if state["stage"] != "playing":
        return

    while state["stage"] == "playing":
        has_active_controller = any(
            player.get("controller_id") and not player["folded"]
            for player in state["players"]
        )
        if has_active_controller:
            break

        before_logs = len(state.get("log", []))
        process_ai_turns(state)
        resolve_after_action(state)
        if state.get("pending_showdown") and _ready_for_showdown(state):
            for other in state["players"]:
                if not other["folded"]:
                    other["revealed"] = True
            finalize_game(state, "玩家全押亮牌")
            state["pending_showdown"] = False
            break

        if len(state.get("log", [])) == before_logs:
            break


def _ready_for_showdown(state: dict) -> bool:
    if not state.get("pending_showdown"):
        return False
    for player in state["players"]:
        if player["folded"]:
            continue
        if player["chips"] > 0 and state["current_bet"] > player["current_bet"]:
            return False
    return True


def resolve_after_action(state: dict) -> None:
    if state["stage"] != "playing":
        return

    active_players = [player for player in state["players"] if not player["folded"]]
    if len(active_players) <= 1:
        finalize_game(state, "只剩一名玩家")


def finalize_game(state: dict, reason: Optional[str] = None) -> None:
    if state["stage"] == "finished":
        return

    state["next_round_available"] = False
    state["pending_showdown"] = False
    active_players = [player for player in state["players"] if not player["folded"]]
    if not active_players:
        state["winner"] = []
        state["stage"] = "finished"
        if reason:
            add_log(state, f"对局结束：{reason}")
        return

    hands = [(player, to_cards(player["cards"])) for player in active_players]
    winners = [hands[0]]

    for candidate in hands[1:]:
        outcome = compare_hands(candidate[1], winners[0][1])
        if outcome == -1:
            winners = [candidate]
        elif outcome == 0:
            winners.append(candidate)

    for player, cards_obj in hands:
        if player["folded"]:
            continue
        rank, _values = evaluate_hand(cards_obj)
        card_strings = " ".join(f"{card.suit}{card.rank}" for card in cards_obj)
        if card_strings:
            add_log(state, f"{player['name']} 亮牌：{HAND_NAME[rank]}（{card_strings}）")
        else:
            add_log(state, f"{player['name']} 亮牌：{HAND_NAME[rank]}")

    winner_names = [player["name"] for player, _cards in winners]
    state["winner"] = winner_names
    state["stage"] = "finished"

    pot_total = state["pot"]

    for player in state["players"]:
        player["revealed"] = True

    if reason:
        add_log(state, f"对局结束：{reason}")

    if len(winner_names) == 1:
        add_log(state, f"{winner_names[0]} 获胜，赢得底池 {pot_total}")
    else:
        joined = "、".join(winner_names)
        add_log(state, f"平局：{joined} 平分底池 {pot_total}")

    if winners:
        share, remainder = divmod(pot_total, len(winners))
        for idx, (player, _cards) in enumerate(winners):
            payout = share + (1 if idx < remainder else 0)
            player["chips"] += payout
    state["pot"] = 0

    result_players = []
    for player in state["players"]:
        cards_obj = to_cards(player["cards"]) if player["cards"] else []
        if player["folded"] and player["name"] not in winner_names:
            display_cards: List[Dict[str, str]] = []
            hand_rank = None
            values: List[int] = []
        else:
            display_cards = deepcopy(player["cards"])
            if cards_obj:
                hand_rank, values = evaluate_hand(cards_obj)
            else:
                hand_rank = None
                values = []

        result_players.append(
            {
                "name": player["name"],
                "cards": display_cards,
                "folded": player["folded"],
                "chips": player["chips"],
                "revealed": player["revealed"],
                "hand_rank": HAND_NAME.get(hand_rank) if hand_rank else None,
            }
        )

    state["last_result"] = {
        "round": state["round"],
        "winners": winner_names,
        "reason": reason,
        "pot": pot_total,
        "players": result_players,
    }

    check_game_continuation(state)


def ai_consider_swap(
    state: dict,
    player: dict,
    cards: List[Card],
    rank: HandRank,
    values: List[int],
) -> bool:
    if player.get("swapped"):
        return False
    if not state.get("deck"):
        return False
    if rank >= HandRank.FLUSH:
        return False
    if rank == HandRank.PAIR and values and values[0] >= RANKS.index("K"):
        return False
    if rank == HandRank.HIGH_CARD and values and values[0] >= RANKS.index("Q"):
        return False

    swaps_left = MAX_SWAPS_PER_ROUND - (player.get("swap_count", 0) or 0)
    if swaps_left <= 0:
        return False

    lowest_index = min(range(len(cards)), key=lambda idx: cards[idx].rank_value())
    new_card = draw_card(state)
    if not new_card:
        return False

    discarded = cards[lowest_index]
    cards[lowest_index] = new_card
    player["cards"] = serialize_hand(cards)
    player["swapped"] = True
    player["swap_count"] = player.get("swap_count", 0) + 1
    add_log(state, f"{player['name']} 决定换牌")

    # 丢弃的牌可以忽略或加入弃牌堆，这里直接忽略
    return True


def check_game_continuation(state: dict) -> None:
    active_with_chips = [player for player in state["players"] if player["chips"] > 0]
    if len(active_with_chips) <= 1:
        state["stage"] = "game_over"
        state["next_round_available"] = False
        if active_with_chips:
            winner_name = active_with_chips[0]["name"]
            state["winner"] = [winner_name]
            add_log(state, f"游戏结束，{winner_name} 获得全部筹码")
        else:
            state["winner"] = []
            add_log(state, "游戏结束，所有玩家筹码耗尽")
        return

    state["next_round_available"] = True
    add_log(state, "亮牌完成，等待玩家选择是否继续下一局")


def continue_next_round(state: dict) -> bool:
    if state.get("stage") != "finished":
        return False
    if not state.get("next_round_available"):
        return False

    add_log(state, "玩家选择继续下一局")
    start_new_round(state, reset_log=False)
    return True


def get_public_state(state: dict, viewer_id: Optional[str] = None) -> dict:
    human_index = state["human_index"]
    public_players = []
    viewer_index: Optional[int] = None
    is_lan_mode = state.get("mode") == "lan"

    for index, player in enumerate(state["players"]):
        show_cards = []
        is_self = viewer_id is not None and player.get("controller_id") == viewer_id
        if is_self:
            viewer_index = index

        if player["folded"]:
            if state["stage"] == "finished":
                show_cards = player["cards"]
        elif (
            player["revealed"]
            or (index == human_index and not is_lan_mode)
            or state["stage"] in {"finished", "game_over"}
            or is_self
        ):
            show_cards = player["cards"]
        else:
            show_cards = [{"suit": "?", "rank": "?"} for _ in player["cards"]]

        hand_rank_text = None
        if (
            not player["folded"]
            and player["cards"]
            and (
                player["revealed"]
                or (index == human_index and not is_lan_mode)
                or is_self
                or state["stage"] in {"finished", "game_over"}
            )
        ):
            rank, _ = evaluate_hand(to_cards(player["cards"]))
            hand_rank_text = HAND_NAME.get(rank)

        public_players.append(
            {
                "name": player["name"],
                "cards": show_cards,
                "chips": player["chips"],
                "current_bet": player["current_bet"],
                "folded": player["folded"],
                "revealed": player["revealed"],
                "is_human": player["is_human"],
                "hand_rank": hand_rank_text,
                "controller_name": player.get("controller_name"),
                "has_controller": player.get("controller_id") is not None,
                "is_self": is_self,
                "all_in": player.get("all_in", False),
            }
        )

    available_actions: List[str] = []
    if (
        state["stage"] == "playing"
        and viewer_index is not None
        and 0 <= viewer_index < len(state["players"])
    ):
        actor = state["players"][viewer_index]
        if actor.get("controller_id") == viewer_id and not actor["folded"]:
            difference = state["current_bet"] - actor["current_bet"]
            if actor["chips"] > 0 or difference > 0:
                available_actions.append("bet")
                available_actions.append("all_in")
            available_actions.append("fold")
            available_actions.append("reveal")
    elif state["stage"] == "finished" and state.get("next_round_available"):
        available_actions.append("continue")

    return {
        "players": public_players,
        "pot": state["pot"],
        "current_bet": state["current_bet"],
        "minimum_raise": state["minimum_raise"],
        "stage": state["stage"],
        "winner": state["winner"],
        "log": [entry["message"] for entry in state.get("log", [])],
        "actions": available_actions,
        "human_index": human_index,
        "round": state.get("round", 0),
        "last_result": state.get("last_result"),
        "next_round_available": state.get("next_round_available", False),
        "mode": state.get("mode", "ai"),
        "game_id": state.get("game_id"),
        "viewer_index": viewer_index,
        "viewer_id": viewer_id,
    }
