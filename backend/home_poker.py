"""Single-hand, fixed-limit Hold'em with Émoi's fictional points ledger."""
from collections import Counter
from itertools import combinations, product
from random import SystemRandom

from fastapi import HTTPException

try:
    from . import home_wallet as wallet
except ImportError:
    import home_wallet as wallet


RANDOM = SystemRandom()
STREETS = ("preflop", "flop", "turn", "river")
RANKS = ("高牌", "一对", "两对", "三条", "顺子", "同花", "葫芦", "四条", "同花顺")
MIN_POINTS = 30


def _five(cards):
    ranks, suits = zip(*cards)
    counts = Counter(ranks)
    groups = sorted(((count, rank) for rank, count in counts.items()), reverse=True)
    values = sorted(ranks, reverse=True)
    straight = 0
    if len(counts) == 5:
        if values[0] - values[4] == 4:
            straight = values[0]
        elif values == [14, 5, 4, 3, 2]:
            straight = 5
    flush = len(set(suits)) == 1
    shape = [count for count, _ in groups]
    order = [rank for _, rank in groups]
    if straight and flush:
        return 8, straight
    if shape == [4, 1]:
        return 7, *order
    if shape == [3, 2]:
        return 6, *order
    if flush:
        return 5, *values
    if straight:
        return 4, straight
    if shape[0] == 3:
        return 3, *order
    if shape[:2] == [2, 2]:
        return 2, *order
    if shape[0] == 2:
        return 1, *order
    return 0, *values


def rank(cards):
    return max(_five(combo) for combo in combinations(cards, 5))


def _step_size(state):
    return 2 if state["street"] < 2 else 4


def _due(state, player):
    return state["bet"] - player["paid"]


def _log(state, seat, action, points=0):
    state["log"].append({"seat": seat, "street": STREETS[state["street"]], "action": action, "points": points})


def _pay(player, points):
    player["paid"] += points
    player["stack"] -= points


def _finish(state, *, cancelled=False):
    players = state["players"]
    alive = [index for index, player in enumerate(players) if not player["folded"]]
    result = {"winners": [], "hands": {}, "cancelled": cancelled}
    if cancelled:
        for player in players:
            player["stack"] = state["buy_in"]
    else:
        if len(alive) > 1:
            scores = {index: rank(players[index]["cards"] + state["board"]) for index in alive}
            top = max(scores.values())
            alive = [index for index in alive if scores[index] == top]
            result["hands"] = {index: RANKS[score[0]] for index, score in scores.items()}
        # Remainders go clockwise starting at the first active seat left of the dealer.
        alive.sort(key=lambda index: (index - state["dealer"] - 1) % len(players))
        award, remainder = divmod(state["pot"] + sum(player["paid"] for player in players), len(alive))
        for position, index in enumerate(alive):
            players[index]["stack"] += award + (position < remainder)
        result["winners"] = alive
    state.update(result=result, turn=None)
    return "draw" if cancelled or len(alive) > 1 else "owner" if alive[0] == 0 else "contact"


def _act(state, action):
    seat = state["turn"]
    player = state["players"][seat]
    due = _due(state, player)
    if action == "fold":
        player["folded"] = True
    elif action == "call":
        _pay(player, due)
    elif action == "raise" and not state["raised"]:
        increase = _step_size(state)
        _pay(player, due + increase)
        state.update(bet=player["paid"], raised=True)
        state["waiting"] = [i for i, p in enumerate(state["players"]) if i != seat and not p["folded"]]
    else:
        raise HTTPException(422, "当前行动不可用")
    _log(state, seat, "check" if action == "call" and not due else action,
         due + _step_size(state) if action == "raise" else due if action == "call" else 0)
    players = state["players"]
    if sum(not other["folded"] for other in players) == 1:
        return _finish(state)
    state["waiting"] = [i for i in state["waiting"] if i != seat]
    if not state["waiting"]:
        if state["street"] == 3:
            return _finish(state)
        state["pot"] += sum(p["paid"] for p in players)
        for current in players:
            current["paid"] = 0
        state.update(street=state["street"] + 1, bet=0, raised=False)
        state["deck"].pop()  # Burn before dealing each street.
        state["board"].extend(state["deck"].pop() for _ in range(3 if state["street"] == 1 else 1))
        state["waiting"] = [i for i, p in enumerate(players) if not p["folded"]]
        seat = state["dealer"]
    state["turn"] = min(state["waiting"], key=lambda i: (i - seat - 1) % len(players))
    return None


def _opponent_action(state):
    player = state["players"][state["turn"]]
    cards, board = player["cards"], state["board"]
    if board:
        strong = rank(cards + board) > rank(board) if len(board) == 5 else rank(cards + board)[0] >= 2
    else:
        strong = cards[0][0] == cards[1][0] or min(cards[0][0], cards[1][0]) >= 11
    if _due(state, player) and not strong and RANDOM.random() < 0.23:
        return "fold"
    if strong and not state["raised"] and RANDOM.random() < 0.55:
        return "raise"
    return "call"


def _advance(state, winner=None):
    while winner is None and state["turn"] != 0:
        winner = _act(state, _opponent_action(state))
    return winner


def new_game(db, ident, person, second, points):
    if db.execute("SELECT 1 FROM emoi_play_games WHERE kind='poker' AND winner IS NULL").fetchone():
        raise HTTPException(409, "请先继续或收掉尚未结束的德州牌桌")
    deck = list(product(range(2, 15), "SHDC"))
    RANDOM.shuffle(deck)
    players = [{"id": wallet.OWNER, "name": "我"}]
    players.extend({"id": p["id"], "name": p["name"]} for p in (person, second) if p is not None)
    for player in players:
        wallet.change(db, player["id"], -points, "table_buy_in", ident, "德州扑克")
        player.update(stack=points, paid=0, folded=False, cards=[deck.pop(), deck.pop()])
    count = len(players)
    dealer = RANDOM.randrange(count)
    small = dealer if count == 2 else (dealer + 1) % count
    big = (small + 1) % count
    state = {"players": players, "deck": deck, "board": [], "buy_in": points, "pot": 0, "dealer": dealer,
             "street": 0, "bet": 2, "raised": False, "turn": (big + 1) % count,
             "waiting": list(range(count)), "log": [], "result": None, "selection": "rules"}
    _pay(players[small], 1)
    _pay(players[big], 2)
    _log(state, small, "small_blind", 1)
    _log(state, big, "big_blind", 2)
    return state, _advance(state)


def turn(state, action):
    if action == "cancel":
        return _finish(state, cancelled=True)
    if state["turn"] != 0:
        raise HTTPException(409, "当前未轮到你")
    return _advance(state, _act(state, action))


def settle(db, ident, state):
    kind = "table_refund" if state["result"]["cancelled"] else "table_payout"
    for player in state["players"]:
        wallet.change(db, player["id"], player["stack"], kind, ident, "德州扑克")


def public(state):
    show = state["result"]["hands"] if state["result"] else {}
    players = [{**p, "cards": p["cards"] if seat == 0 or str(seat) in show or seat in show else []}
               for seat, p in enumerate(state["players"])]
    return {
        "selection": state["selection"], "players": players, "board": state["board"],
        "pot": state["pot"] + sum(p["paid"] for p in players), "buy_in": state["buy_in"],
        "dealer": state["dealer"], "street": STREETS[state["street"]], "log": state["log"], "result": state["result"],
        "call": _due(state, players[0]) if state["turn"] == 0 else None,
        "raise_by": None if state["raised"] or state["turn"] is None else _step_size(state),
    }
