import random
import string
from typing import Dict, Optional
from uuid import uuid4

from flask import Flask, jsonify, render_template, request, session
from flask_socketio import SocketIO, close_room, emit, join_room, leave_room

from game import (
    add_log,
    continue_next_round,
    create_game_state,
    get_public_state,
    process_player_action,
)

app = Flask(__name__, static_folder="static", template_folder="templates")
app.secret_key = "dev-secret-key"
socketio = SocketIO(app, cors_allowed_origins="*")


PLAYER_NAMES = ["你", "对手A", "对手B", "对手C"]
LAN_PLAYER_NAMES = ["玩家A", "玩家B", "玩家C", "玩家D"]
GAME_SESSIONS: Dict[str, dict] = {}
SOCKET_PLAYERS: Dict[str, Dict[str, str]] = {}
SOCKET_SIDS: Dict[str, str] = {}
ROOM_CODE_CHARS = string.ascii_uppercase + string.digits


def _generate_room_code(length: int = 6) -> str:
    return "".join(random.choices(ROOM_CODE_CHARS, k=length))


def _normalize_room_code(code: str) -> Optional[str]:
    if not code:
        return None
    filtered = "".join(ch for ch in code.upper() if ch in ROOM_CODE_CHARS)
    if len(filtered) < 4 or len(filtered) > 12:
        return None
    return filtered


def broadcast_state(state: dict) -> None:
    game_id = state.get("game_id")
    if not game_id:
        return

    base_state = get_public_state(state)
    base_state["player_id"] = None
    socketio.emit("state", base_state, room=game_id)

    for player_id, info in list(SOCKET_PLAYERS.items()):
        if info.get("game_id") != game_id:
            continue
        sid = info.get("sid")
        if not sid:
            continue
        personalized = get_public_state(state, player_id)
        personalized["player_id"] = player_id
        socketio.emit("state", personalized, to=sid)


def terminate_game(game_id: str, message: str) -> None:
    state = GAME_SESSIONS.pop(game_id, None)
    socketio.emit("terminated", {"message": message}, room=game_id)
    close_room(game_id)

    for player_id, info in list(SOCKET_PLAYERS.items()):
        if info.get("game_id") != game_id:
            continue
        sid = info.get("sid")
        SOCKET_PLAYERS.pop(player_id, None)
        if sid:
            SOCKET_SIDS.pop(sid, None)


def release_player(game_id: str, player_id: str, *, log_event: bool = True, fold: bool = True):
    state = GAME_SESSIONS.get(game_id)
    info = SOCKET_PLAYERS.pop(player_id, None)
    if info:
        sid = info.get("sid")
        if sid:
            SOCKET_SIDS.pop(sid, None)
            leave_room(game_id, sid=sid)

    if not state:
        return "missing", None, None

    seat_index = None
    for idx, player in enumerate(state["players"]):
        if player.get("controller_id") == player_id:
            seat_index = idx
            break

    if seat_index is None:
        return "missing", None, state

    seat = state["players"][seat_index]
    nickname = seat.get("controller_name") or seat.get("name") or "玩家"

    if fold and state["stage"] == "playing" and not seat["folded"]:
        process_player_action(state, "fold", actor_index=seat_index)
    else:
        if log_event:
            add_log(state, f"{nickname} 离开了房间")

    seat["controller_id"] = None
    seat["controller_name"] = None
    seat["is_human"] = False
    seat["name"] = seat.get("default_name", seat.get("name", nickname))
    seat["all_in"] = False

    if state["stage"] != "playing":
        seat["folded"] = False
        seat["all_in"] = False
        seat["revealed"] = False

    if state.get("mode") == "lan" and seat_index == 0:
        terminate_game(game_id, f"{nickname} 离开房间，房间已解散")
        return "terminated", nickname, None

    return "released", nickname, state


@socketio.on("register")
def handle_register(data):
    player_id = (data or {}).get("player_id")
    game_id = (data or {}).get("game_id")
    if not player_id or not game_id:
        emit("terminated", {"message": "缺少身份信息"})
        return

    state = GAME_SESSIONS.get(game_id)
    if not state:
        emit("terminated", {"message": "房间不存在或已结束"})
        return

    previous = SOCKET_PLAYERS.get(player_id)
    if previous:
        old_sid = previous.get("sid")
        if old_sid:
            SOCKET_SIDS.pop(old_sid, None)
            leave_room(previous.get("game_id"), sid=old_sid)

    join_room(game_id)
    SOCKET_PLAYERS[player_id] = {"sid": request.sid, "game_id": game_id}
    SOCKET_SIDS[request.sid] = player_id

    payload = get_public_state(state, player_id)
    payload["player_id"] = player_id
    emit("state", payload)


@socketio.on("disconnect")
def handle_disconnect():
    sid = request.sid
    player_id = SOCKET_SIDS.pop(sid, None)
    if not player_id:
        return
    info = SOCKET_PLAYERS.pop(player_id, None)
    if not info:
        return

    game_id = info.get("game_id")
    if not game_id:
        return

    state = GAME_SESSIONS.get(game_id)
    if not state:
        return

    result, nickname, updated_state = release_player(game_id, player_id)

    if result == "terminated":
        return

    if result == "released" and updated_state:
        socketio.emit("player_left", {"message": f"{nickname} 离开了房间"}, room=game_id)
        broadcast_state(updated_state)




@app.route("/")
def index():
    return render_template("index.html")


def _get_state() -> Optional[dict]:
    game_id = session.get("game_id")
    if not game_id:
        return None
    return GAME_SESSIONS.get(game_id)


@app.post("/api/start")
def start_game():
    payload = request.get_json(silent=True) or {}
    mode = (payload.get("mode") or "ai").lower()
    player_name = (payload.get("player_name") or "你").strip() or "你"
    player_name = player_name[:12]
    requested_code = _normalize_room_code(payload.get("game_id"))
    player_id = str(uuid4())

    if mode == "lan":
        game_id = requested_code or _generate_room_code()
        while game_id in GAME_SESSIONS:
            if requested_code:
                return jsonify({"error": "房间号已存在"}), 400
            game_id = _generate_room_code()
        state = create_game_state(LAN_PLAYER_NAMES, human_index=0, mode="lan")
        state["players"][0]["name"] = player_name
    else:
        mode = "ai"
        game_id = str(uuid4())
        state = create_game_state(PLAYER_NAMES, human_index=0, mode="ai")
        state["players"][0]["name"] = player_name or PLAYER_NAMES[0]

    state["players"][0]["controller_id"] = player_id
    state["players"][0]["controller_name"] = player_name
    state["players"][0]["is_human"] = True
    state["game_id"] = game_id

    GAME_SESSIONS[game_id] = state
    session["game_id"] = game_id
    session["player_id"] = player_id
    session["mode"] = mode

    public_state = get_public_state(state, player_id)
    public_state["game_id"] = game_id
    public_state["player_id"] = player_id

    if mode == "lan":
        broadcast_state(state)

    return jsonify(public_state)


@app.get("/api/state")
def fetch_state():
    state = _get_state()
    if not state:
        return jsonify({"error": "当前没有进行中的对局"}), 404
    viewer_id = session.get("player_id")
    public_state = get_public_state(state, viewer_id)
    public_state["game_id"] = session.get("game_id")
    public_state["player_id"] = viewer_id
    return jsonify(public_state)


@app.post("/api/action")
def act():
    state = _get_state()
    if not state:
        return jsonify({"error": "当前没有进行中的对局"}), 404

    payload = request.get_json(silent=True) or {}
    action = payload.get("action")
    amount = payload.get("amount")
    player_id = session.get("player_id")

    if not action:
        return jsonify({"error": "缺少动作类型"}), 400

    actor_index: Optional[int] = None
    if player_id:
        for idx, player in enumerate(state["players"]):
            if player.get("controller_id") == player_id:
                actor_index = idx
                break

    if actor_index is None:
        if state.get("mode") == "lan":
            return jsonify({"error": "没有控制该座位的权限"}), 403
        actor_index = state["human_index"]

    try:
        process_player_action(state, action, amount, actor_index)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    public_state = get_public_state(state, player_id)
    public_state["game_id"] = session["game_id"]
    public_state["player_id"] = player_id

    broadcast_state(state)

    return jsonify(public_state)


@app.post("/api/continue")
def continue_round():
    state = _get_state()
    if not state:
        return jsonify({"error": "当前没有进行中的对局"}), 404

    if not continue_next_round(state):
        return jsonify({"error": "当前无法继续"}), 400

    viewer_id = session.get("player_id")
    public_state = get_public_state(state, viewer_id)
    public_state["game_id"] = session["game_id"]
    public_state["player_id"] = viewer_id

    broadcast_state(state)

    return jsonify(public_state)


@app.post("/api/lan/join")
def join_lan():
    payload = request.get_json(silent=True) or {}
    game_id = _normalize_room_code(payload.get("game_id"))
    player_name = (payload.get("player_name") or "玩家").strip()
    if not game_id or not player_name:
        return jsonify({"error": "缺少房间号或玩家昵称"}), 400
    player_name = player_name[:12]

    state = GAME_SESSIONS.get(game_id)
    if not state or state.get("mode") != "lan":
        return jsonify({"error": "房间不存在或模式错误"}), 404

    existing_id = session.get("player_id")
    previous_game = session.get("game_id")
    if existing_id and previous_game:
        result, _, prev_state = release_player(previous_game, existing_id, log_event=False, fold=True)
        if result == "released" and prev_state:
            broadcast_state(prev_state)

    seat = None
    for player in state["players"]:
        if player.get("controller_id") is None and player["chips"] > 0:
            seat = player
            break

    if seat is None:
        return jsonify({"error": "房间已满或不可加入"}), 400

    player_id = str(uuid4())
    seat["controller_id"] = player_id
    seat["controller_name"] = player_name
    seat["name"] = player_name
    seat["is_human"] = True
    seat["folded"] = False
    seat["all_in"] = False
    seat["revealed"] = False

    add_log(state, f"{player_name} 加入了房间")

    session["game_id"] = game_id
    session["player_id"] = player_id
    session["mode"] = "lan"

    state["game_id"] = game_id

    public_state = get_public_state(state, player_id)
    public_state["game_id"] = game_id
    public_state["player_id"] = player_id

    broadcast_state(state)

    return jsonify(public_state)


@app.post("/api/leave")
def leave_game():
    player_id = session.get("player_id")
    game_id = session.get("game_id")
    mode = session.get("mode")

    if not player_id or not game_id:
        session.pop("player_id", None)
        session.pop("game_id", None)
        session.pop("mode", None)
        return jsonify({"message": "已退出"})

    result, nickname, state = release_player(game_id, player_id)

    session.pop("player_id", None)
    session.pop("game_id", None)
    session.pop("mode", None)

    if result == "terminated":
        return jsonify({"message": "房间已解散"})

    if state:
        broadcast_state(state)

    return jsonify({"message": f"{nickname or '玩家'} 已退出"})


if __name__ == "__main__":
    socketio.run(app, debug=True, host="0.0.0.0", port=2333, allow_unsafe_werkzeug=True)
