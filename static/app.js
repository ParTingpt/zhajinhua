const suitDisplay = {
    S: "黑桃",
    H: "红桃",
    D: "方块",
    C: "梅花",
};

const suitSymbol = {
    S: "♠",
    H: "♥",
    D: "♦",
    C: "♣",
};

const suitClass = {
    S: "spade",
    H: "heart",
    D: "diamond",
    C: "club",
};

let currentState = null;
let currentMode = null;
let currentGameId = null;
let playerId = null;
let viewerIndex = null;
let socket = null;
let socketConnected = false;
let pendingRegister = false;
let reconnectTimer = null;
let syncTimer = null;

const dom = {
    players: document.getElementById("players"),
    log: document.getElementById("event-log"),
    status: document.getElementById("status"),
    pot: document.getElementById("pot-value"),
    bet: document.getElementById("bet-value"),
    round: document.getElementById("round-value"),
    betInput: document.getElementById("bet-amount"),
    startButton: document.getElementById("start-button"),
    betButton: document.getElementById("bet-button"),
    allInButton: document.getElementById("allin-button"),
    revealButton: document.getElementById("reveal-button"),
    foldButton: document.getElementById("fold-button"),
    lastResult: document.getElementById("last-result"),
    overlay: document.getElementById("continue-overlay"),
    continueButton: document.getElementById("continue-button"),
    overlayMessage: document.querySelector(".overlay-message"),
    modeOverlay: document.getElementById("mode-overlay"),
    modeAiButton: document.getElementById("mode-ai"),
    modeLanButton: document.getElementById("mode-lan"),
    lanSetup: document.getElementById("lan-setup"),
    lanCreateButton: document.getElementById("lan-create-button"),
    lanJoinButton: document.getElementById("lan-join-button"),
    lanPlayerName: document.getElementById("lan-player-name"),
    lanGameCode: document.getElementById("lan-game-code"),
    lanInfo: document.getElementById("lan-info"),
    gameCodeWrapper: document.getElementById("game-code-wrapper"),
    gameCodeValue: document.getElementById("game-code-value"),
    exitButton: document.getElementById("exit-button"),
};

function isCardHidden(card) {
    return !card || card.rank === "?" || card.suit === "?";
}

function formatCard(card) {
    if (isCardHidden(card)) {
        return "?";
    }
    const symbol = suitSymbol[card.suit] ?? card.suit;
    return `${symbol}${card.rank}`;
}

function showModeOverlay(showLanSetup = false) {
    if (!dom.modeOverlay) return;
    dom.modeOverlay.classList.remove("hidden");
    if (dom.lanSetup) {
        if (showLanSetup) {
            dom.lanSetup.classList.remove("hidden");
            if (dom.lanInfo && currentGameId) {
                dom.lanInfo.textContent = `当前房间号：${currentGameId}`;
            }
        } else {
            dom.lanSetup.classList.add("hidden");
        }
    }
    if (dom.lanInfo) {
        if (!showLanSetup || !currentGameId) {
            dom.lanInfo.textContent = "";
        }
    }
    if (dom.lanGameCode) {
        dom.lanGameCode.value = "";
    }
}

function hideModeOverlay() {
    if (!dom.modeOverlay) return;
    dom.modeOverlay.classList.add("hidden");
}

function updateLanInfo(text) {
    if (dom.lanInfo) {
        dom.lanInfo.textContent = text || "";
    }
}

function registerSocket() {
    if (!socket || !socketConnected) {
        pendingRegister = true;
        return;
    }
    if (!currentGameId || !playerId) {
        pendingRegister = true;
        return;
    }
    socket.emit("register", { game_id: currentGameId, player_id: playerId });
    pendingRegister = false;
}

function ensureSocketConnection() {
    if (typeof io === "undefined") {
        return;
    }
    if (socket && socketConnected) {
        registerSocket();
        return;
    }
    if (socket) {
        return;
    }
    socket = io();

    socket.on("connect", () => {
        socketConnected = true;
        registerSocket();
    });

    socket.on("disconnect", () => {
        socketConnected = false;
        pendingRegister = true;
        if (reconnectTimer) {
            clearTimeout(reconnectTimer);
        }
        reconnectTimer = setTimeout(() => {
            if (socket && !socketConnected) {
                socket.connect();
            }
        }, 2000);
    });

    socket.on("state", (state) => {
        applyState(state);
    });

    socket.on("terminated", (payload) => {
        const msg = payload?.message ?? "房间已结束";
        const showLan = currentMode === "lan";
        showModeOverlay(showLan);
        if (showLan) {
            updateLanInfo(msg);
        }
        dom.status.textContent = msg;
        currentGameId = null;
        playerId = null;
        viewerIndex = null;
        currentState = null;
    });

    socket.on("player_left", (payload) => {
        const msg = payload?.message ?? "有玩家离开";
        updateLanInfo(msg);
        dom.status.textContent = msg;
    });

    registerSocket();
}

function ensureAutoSync() {
    if (currentMode === "lan") {
        if (!syncTimer) {
            syncTimer = setInterval(() => {
                if (!socketConnected) {
                    fetchState();
                }
            }, 2000);
        }
    } else if (syncTimer) {
        clearInterval(syncTimer);
        syncTimer = null;
    }
}

function applyState(state, message) {
    currentState = state;
    currentMode = state.mode ?? currentMode ?? "ai";
    currentGameId = state.game_id ?? currentGameId ?? null;
    viewerIndex = typeof state.viewer_index === "number" ? state.viewer_index : null;
    if (state.player_id) {
        playerId = state.player_id;
    }

    renderInfo(state);
    renderPlayers(state);
    renderLog(state.log ?? []);
    renderLastResult(state);
    updateControls(state);
    updateStatus(state, message);

    if (dom.modeOverlay) {
        dom.modeOverlay.classList.add("hidden");
    }

    pendingRegister = true;
    ensureSocketConnection();
    registerSocket();
    ensureAutoSync();
}

function renderInfo(state) {
    dom.pot.textContent = state.pot ?? 0;
    dom.bet.textContent = state.current_bet ?? 0;
    dom.round.textContent = state.round ?? 0;

    if (dom.gameCodeWrapper) {
        if (state.mode === "lan" && state.game_id) {
            dom.gameCodeWrapper.classList.remove("hidden");
            dom.gameCodeValue.textContent = state.game_id;
        } else {
            dom.gameCodeWrapper.classList.add("hidden");
            dom.gameCodeValue.textContent = "—";
        }
    }
}

function renderPlayers(state) {
    dom.players.innerHTML = "";
    const stage = state.stage;

    state.players.forEach((player) => {
        const section = document.createElement("section");
        section.className = "hand";
        if (player.folded) {
            section.classList.add("folded");
        }
        if (player.is_self) {
            section.classList.add("self");
        }

        const allCardsVisible =
            Array.isArray(player.cards) && player.cards.length > 0 && player.cards.every((card) => !isCardHidden(card));
        const shouldHighlight = !player.folded && allCardsVisible && (player.revealed || stage !== "playing");
        if (shouldHighlight) {
            section.classList.add("revealed");
        }

        const title = document.createElement("h2");
        const controllerLabel = player.has_controller && player.controller_name ? `（${player.controller_name}）` : "";
        title.textContent = player.folded ? `${player.name}（已弃牌）` : `${player.name}${controllerLabel}`;
        section.appendChild(title);

        if (player.hand_rank && !player.folded) {
            const badge = document.createElement("span");
            badge.className = "hand-badge";
            badge.textContent = player.hand_rank;
            section.appendChild(badge);
        }

        const list = document.createElement("ul");
        list.className = "card-list";
        const cards = Array.isArray(player.cards) && player.cards.length ? player.cards : Array(3).fill(null);
        cards.forEach((card) => {
            list.appendChild(createCardElement(card));
        });
        section.appendChild(list);

        if (player.hand_rank && !player.folded) {
            const rankEl = document.createElement("p");
            rankEl.className = "hand-rank";
            rankEl.textContent = `牌型：${player.hand_rank}`;
            section.appendChild(rankEl);
        } else if (player.folded) {
            const rankEl = document.createElement("p");
            rankEl.className = "hand-rank";
            rankEl.textContent = "状态：已弃牌";
            section.appendChild(rankEl);
        }

        const info = document.createElement("p");
        info.className = "player-info";
        const infoParts = [`筹码：${player.chips}`, `当前注：${player.current_bet}`];
        if (player.all_in) {
            infoParts.push("状态：全押");
        } else if (player.folded) {
            infoParts.push("状态：已弃牌");
        }
        info.textContent = infoParts.join(" | ");
        section.appendChild(info);

        dom.players.appendChild(section);
    });
}

function createCardElement(card) {
    const item = document.createElement("li");
    item.className = "card";

    if (isCardHidden(card)) {
        const back = document.createElement("div");
        back.className = "card-back";
        item.appendChild(back);
        return item;
    }

    const suit = suitSymbol[card.suit] ?? card.suit;
    const face = document.createElement("div");
    face.className = `card-face ${suitClass[card.suit] ?? ""}`;

    const topCorner = document.createElement("div");
    topCorner.className = "corner top";
    topCorner.innerHTML = `<span class="rank">${card.rank}</span><span class="corner-suit">${suit}</span>`;
    face.appendChild(topCorner);

    const bottomCorner = document.createElement("div");
    bottomCorner.className = "corner bottom";
    bottomCorner.innerHTML = `<span class="rank">${card.rank}</span><span class="corner-suit">${suit}</span>`;
    face.appendChild(bottomCorner);

    const centerSuit = document.createElement("div");
    centerSuit.className = "center-suit";
    centerSuit.textContent = suit;
    face.appendChild(centerSuit);

    item.appendChild(face);
    return item;
}

function renderLog(entries) {
    dom.log.innerHTML = "";
    const suitRegex = /\b([SHDC])([0-9]{1,2}|[AJQK])\b/g;

    entries.forEach((message) => {
        const converted = message.replace(suitRegex, (_, suit, rank) => `${suitSymbol[suit] ?? suit}${rank}`);
        const item = document.createElement("li");
        item.textContent = converted;
        dom.log.appendChild(item);
    });
    dom.log.scrollTop = dom.log.scrollHeight;
}

function renderLastResult(state) {
    const container = dom.lastResult;
    if (!container) {
        return;
    }

    container.innerHTML = "";
    const lastResult = state.last_result;
    if (!lastResult || !Array.isArray(lastResult.players) || lastResult.players.length === 0) {
        const empty = document.createElement("li");
        empty.textContent = "无历史记录";
        container.appendChild(empty);
        return;
    }

    const humanName = state.players[state.human_index]?.name;
    const winners = Array.isArray(lastResult.winners) ? lastResult.winners : [];
    let hasEntry = false;

    const filtered = lastResult.players.filter((player) => {
        if (!player || !player.name) {
            return false;
        }
        if (humanName && player.name === humanName) {
            return false;
        }
        if (player.folded && !winners.includes(player.name)) {
            return false;
        }
        return true;
    });

    filtered.forEach((player) => {
        if (!player || !player.name) {
            return;
        }

        const item = document.createElement("li");
        const handName = player.hand_rank ?? "未知牌型";
        if (player.cards && player.cards.length) {
            const cards = player.cards.map((card) => formatCard(card)).join("，");
            item.textContent = `${player.name}：${handName}（${cards}）`;
        } else {
            item.textContent = `${player.name}：${handName}`;
        }
        container.appendChild(item);
        hasEntry = true;
    });

    if (!hasEntry) {
        const empty = document.createElement("li");
        empty.textContent = "上一局无人亮牌";
        container.appendChild(empty);
    }

    container.scrollTop = 0;
}

function updateControls(state) {
    const actions = state.actions ?? [];
    const viewerIdx = typeof state.viewer_index === "number" ? state.viewer_index : null;
    const viewerPlayer = viewerIdx !== null ? state.players?.[viewerIdx] : null;
    const hasController = Boolean(viewerPlayer?.has_controller && viewerPlayer?.is_self);

    dom.betButton.disabled = !(hasController && actions.includes("bet"));
    if (dom.allInButton) {
        dom.allInButton.disabled = !(hasController && actions.includes("all_in"));
    }
    dom.revealButton.disabled = !(hasController && actions.includes("reveal"));
    dom.foldButton.disabled = !(hasController && actions.includes("fold"));

    const canChangeBet =
        hasController &&
        state.stage === "playing" &&
        actions.includes("bet") &&
        viewerPlayer &&
        state.current_bet === viewerPlayer.current_bet;
    dom.betInput.disabled = !canChangeBet;

    if (dom.startButton) {
        if (state.mode === "lan") {
            dom.startButton.disabled = viewerIdx !== 0;
        } else {
            dom.startButton.disabled = false;
        }
    }
    if (dom.exitButton) {
        dom.exitButton.disabled = !currentGameId;
    }

    updateOverlay(state);
}

function updateOverlay(state) {
    if (!dom.overlay || !dom.continueButton) {
        return;
    }
    if (state.stage === "finished" && state.next_round_available) {
        dom.overlay.classList.remove("hidden");
        dom.continueButton.disabled = false;
        if (dom.overlayMessage) {
            dom.overlayMessage.textContent = buildOverlayMessage(state);
        }
    } else {
        dom.overlay.classList.add("hidden");
    }
}

function buildOverlayMessage(state) {
    const last = state.last_result;
    if (last && Array.isArray(last.winners) && last.winners.length) {
        const winners = last.winners.join("、");
        const pot = last.pot ?? 0;
        if (last.winners.length === 1) {
            return `${winners} 玩家胜利，共赢得 ${pot} 筹码`;
        }
        return `${winners} 玩家平分底池，共赢得 ${pot} 筹码`;
    }
    return "本局结束，是否继续下一局？";
}

function updateStatus(state, message) {
    const shareSuffix = state.mode === "lan" && state.game_id ? ` （房间号：${state.game_id}）` : "";
    if (message) {
        dom.status.textContent = `${message}${shareSuffix}`;
        return;
    }

    if (state.stage === "game_over") {
        if (state.winner && state.winner.length) {
            dom.status.textContent = `游戏结束，${state.winner.join("、")} 拿下所有筹码！${shareSuffix}`;
        } else {
            dom.status.textContent = `游戏结束，所有玩家的筹码都耗尽了。${shareSuffix}`;
        }
        return;
    }

    if (state.stage === "finished") {
        let text;
        if (state.winner && state.winner.length) {
            text = `${state.winner.join("、")} 获胜！`;
        } else {
            text = "对局已结束。";
        }
        if (state.next_round_available) {
            text += " 点击继续开始下一局。";
        }
        dom.status.textContent = `${text}${shareSuffix}`;
        return;
    }

    const human = state.players[state.human_index];
    const difference = state.current_bet - human.current_bet;

    let prefix = "";
    if (
        state.last_result &&
        state.last_result.winners &&
        state.last_result.winners.length &&
        typeof state.last_result.round === "number" &&
        (state.round ?? 0) > 0 &&
        state.last_result.round === (state.round ?? 0) - 1
    ) {
        const winners = state.last_result.winners.join("、");
        const reasonText = state.last_result.reason ? `（${state.last_result.reason}）` : "";
        prefix = `上一局由 ${winners} 获胜${reasonText}。`;
    }

    if (difference > 0) {
        const instruction = `你需要投入 ${difference} 筹码跟注或选择弃牌/亮牌。`;
        dom.status.textContent = prefix ? `${prefix}${instruction}${shareSuffix}` : `${instruction}${shareSuffix}`;
    } else {
        const instruction = "请选择操作：加注、亮牌或弃牌。";
        dom.status.textContent = prefix ? `${prefix}${instruction}${shareSuffix}` : `${instruction}${shareSuffix}`;
    }
}

async function startNewGame({ mode = "ai", playerName } = {}) {
    try {
        const payload = { mode, player_name: playerName };
        if (mode === "lan" && dom.lanGameCode) {
            const customCode = dom.lanGameCode.value.trim().toUpperCase();
            if (customCode) {
                payload.game_id = customCode;
            }
        }
        const response = await fetch("/api/start", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.error ?? "无法开启新局");
        }
        const state = await response.json();
        const message = mode === "lan" ? "房间已创建，等待其他玩家加入。" : "新一局开始，加油！";
        hideModeOverlay();
        applyState(state, message);
        if (mode === "lan" && state.game_id) {
            updateLanInfo(`房间号：${state.game_id}，分享给好友加入`);
        }
        ensureSocketConnection();
    } catch (error) {
        console.error(error);
        updateLanInfo(error.message);
        dom.status.textContent = error.message;
    }
}

async function joinLanGame(gameCode, playerName) {
    try {
        const normalizedCode = gameCode.trim().toUpperCase();
        const response = await fetch("/api/lan/join", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ game_id: normalizedCode, player_name: playerName }),
        });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.error ?? "无法加入房间");
        }
        const state = await response.json();
        hideModeOverlay();
        applyState(state, `已加入房间 ${normalizedCode}`);
        ensureSocketConnection();
    } catch (error) {
        console.error(error);
        updateLanInfo(error.message);
        dom.status.textContent = error.message;
    }
}

async function leaveGame() {
    try {
        const response = await fetch("/api/leave", { method: "POST" });
        if (response.ok) {
            const payload = await response.json().catch(() => ({}));
            if (payload.message) {
                dom.status.textContent = payload.message;
            }
        }
    } catch (error) {
        console.error(error);
    } finally {
        if (syncTimer) {
            clearInterval(syncTimer);
            syncTimer = null;
        }
        if (socket) {
            socketConnected = false;
            socket.disconnect();
            socket = null;
        }
        currentGameId = null;
        playerId = null;
        viewerIndex = null;
        currentState = null;
        pendingRegister = false;
        currentMode = null;
        showModeOverlay(currentMode === "lan");
    }
}

async function fetchState() {
    try {
        const response = await fetch("/api/state");
        if (!response.ok) {
            if (response.status === 404) {
                currentState = null;
                showModeOverlay();
                return;
            }
            throw new Error("无法获取对局状态");
        }
        const state = await response.json();
        applyState(state);
        ensureSocketConnection();
    } catch (error) {
        console.error(error);
        dom.status.textContent = error.message;
    }
}

async function sendAction(action) {
    disableAllButtons(true);
    const payload = { action };
    if (action === "bet") {
        const amount = Number.parseInt(dom.betInput.value, 10);
        if (Number.isFinite(amount) && amount > 0) {
            payload.amount = amount;
        }
    }
    try {
        const response = await fetch("/api/action", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.error ?? "动作执行失败");
        }
        const state = await response.json();
        applyState(state);
    } catch (error) {
        console.error(error);
        updateStatus(currentState ?? { stage: "playing", players: [{ current_bet: 0 }], human_index: 0 }, error.message);
    } finally {
        disableAllButtons(false);
        if (currentState) {
            updateControls(currentState);
        }
    }
}

async function continueGame() {
    if (!dom.continueButton) {
        return;
    }
    dom.continueButton.disabled = true;
    try {
        const response = await fetch("/api/continue", { method: "POST" });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.error ?? "无法继续下一局");
        }
        const state = await response.json();
        applyState(state);
    } catch (error) {
        console.error(error);
        dom.status.textContent = error.message;
        dom.continueButton.disabled = false;
    }
}

function disableAllButtons(disabled) {
    dom.startButton.disabled = disabled;
    dom.betButton.disabled = disabled;
    if (dom.allInButton) {
        dom.allInButton.disabled = disabled;
    }
    dom.revealButton.disabled = disabled;
    dom.foldButton.disabled = disabled;
    if (dom.continueButton) {
        dom.continueButton.disabled = true;
    }
}

document.addEventListener("DOMContentLoaded", () => {
    dom.startButton.addEventListener("click", () => showModeOverlay(currentMode === "lan"));
    dom.betButton.addEventListener("click", () => sendAction("bet"));
    if (dom.allInButton) {
        dom.allInButton.addEventListener("click", () => sendAction("all_in"));
    }
    dom.revealButton.addEventListener("click", () => sendAction("reveal"));
    dom.foldButton.addEventListener("click", () => sendAction("fold"));
    if (dom.continueButton) {
        dom.continueButton.addEventListener("click", continueGame);
    }
    if (dom.modeAiButton) {
        dom.modeAiButton.addEventListener("click", () => {
            const name = dom.lanPlayerName?.value?.trim() || "你";
            startNewGame({ mode: "ai", playerName: name });
        });
    }
    if (dom.modeLanButton) {
        dom.modeLanButton.addEventListener("click", () => {
            if (dom.lanSetup) {
                dom.lanSetup.classList.remove("hidden");
            }
            updateLanInfo("请输入昵称，创建或加入房间");
        });
    }
    if (dom.lanCreateButton) {
        dom.lanCreateButton.addEventListener("click", () => {
            const name = dom.lanPlayerName?.value?.trim();
            if (!name) {
                updateLanInfo("请输入玩家昵称");
                return;
            }
            startNewGame({ mode: "lan", playerName: name });
        });
    }
    if (dom.lanJoinButton) {
        dom.lanJoinButton.addEventListener("click", () => {
            const name = dom.lanPlayerName?.value?.trim();
            const code = dom.lanGameCode?.value?.trim();
            if (!name) {
                updateLanInfo("请输入玩家昵称");
                return;
            }
            if (!code) {
                updateLanInfo("请输入房间号");
                return;
            }
            joinLanGame(code, name);
        });
    }
    if (dom.exitButton) {
        dom.exitButton.addEventListener("click", leaveGame);
    }
    fetchState();
});
