// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// Tests for the Plasma widget's display text, plasmoid/package/contents/ui/format.js.
//
//     node --test tests/format.test.js
//
// format.js is a QML library: without its .pragma line it is plain JavaScript, apart from Qt's
// two time formatters, which are replaced here.
"use strict"
const assert = require("node:assert/strict")
const fs = require("node:fs")
const path = require("node:path")
const test = require("node:test")
const vm = require("node:vm")

const file = path.join(__dirname, "../plasmoid/package/contents/ui/format.js")
const Fmt = vm.createContext({ Qt: { formatTime: () => "16:40", formatDateTime: () => "Mon 09:00" } })
vm.runInContext(fs.readFileSync(file, "utf8").replace(/^\.pragma library$/m, ""), Fmt, file)

const NOW = 1790000000
const session = (id, activity, more) => Object.assign({
    session_id: id, title: id, state: "active", live: true, activity: activity, waiting_for: null,
    cost_usd: 1.5, last_response_at: NOW - 19 * 60
}, more)
const report = (...sessions) => ({ limits: {}, sessions: sessions })
const ids = sessions => Array.from(sessions, s => s.session_id)
const limit = (used, resetsIn) => ({ used_percentage: used, resets_at: NOW + resetsIn, as_of: NOW, expired: false })

test("durations, tokens and the badge", () => {
    assert.deepEqual([-5, 59, 47 * 60, 7980, 270000].map(Fmt.duration), ["<1m", "<1m", "47m", "2h 13m", "3d 3h"])
    assert.deepEqual([null, 512, 811600, 1e6, 1.5e6].map(Fmt.tokens), ["?", "512", "812k", "1M", "1.5M"])
    assert.deepEqual([1, 9, 10].map(Fmt.badgeText), ["1", "9", "9+"])
})

test("the panel lines and level of a limit", () => {
    const lines = l => ({ ...Fmt.compactLines(l, NOW) })
    assert.deepEqual(lines(limit(34.4, 7980)), { top: "34%", bottom: "2h 13m" })
    assert.deepEqual(lines(limit(34.4, -1)), { top: "—", bottom: "reset" })
    assert.deepEqual(lines(null), { top: "—", bottom: "no data" })
    const level = l => Fmt.level(l, NOW, 70, 90)
    assert.deepEqual([limit(69, 60), limit(70, 60), limit(90, 60), limit(90, -1), null].map(level),
                     ["normal", "warn", "critical", "none", "none"])
})

test("which sessions need you and which are finished", () => {
    const all = report(
        session("asks", "needs_input", { waiting_for: "permission prompt" }),
        session("done", "ready"),
        session("long ago", "ready", { state: "idle" }),
        session("never prompted", "ready", { cost_usd: 0 }),
        session("no cost yet", "ready", { cost_usd: null }),
        session("busy", "working"),
        session("closed", "ready", { state: "ended" }),
        session("unknown", null))
    assert.deepEqual(ids(Fmt.needingYou(all, {})), ["asks"])
    assert.deepEqual(ids(Fmt.finished(all, {})), ["done", "long ago"])
    assert.deepEqual(ids(Fmt.unseen(all, null, Fmt.canMarkSeen)), ["asks", "done", "long ago"])
    assert.deepEqual(ids(Fmt.finished(null, {})), [])
})

test("a session marked seen counts again after a new response or for another reason", () => {
    const seen = s => ({ [Fmt.seenKey(s)]: true })
    const done = session("a", "ready")
    assert.deepEqual(ids(Fmt.finished(report(done), seen(done))), [])
    assert.deepEqual(ids(Fmt.finished(report(session("a", "ready", { last_response_at: NOW })), seen(done))), ["a"])
    const asks = session("a", "needs_input", { waiting_for: "permission prompt" })
    const asksMore = session("a", "needs_input", { waiting_for: "input needed" })
    assert.deepEqual(ids(Fmt.needingYou(report(asksMore), seen(asks))), ["a"])
    assert.deepEqual(ids(Fmt.finished(report(done), seen(session("a", "needs_input")))), ["a"])
})

test("a session row's state", () => {
    const state = (s, seen, showActivity = true) => Fmt.sessionState(s, NOW, showActivity, seen)
    assert.equal(state(session("a", "ready"), false), "ready · 19m ago")
    assert.equal(state(session("a", "ready"), true), "ready · 19m ago · seen")
    assert.equal(state(session("a", "needs_input"), true), "needs you · seen")
    assert.equal(state(session("a", "ready"), false, false), "19m ago")
    assert.equal(state(session("a", null, { state: "ended", end_reason: "clear", ended_at: NOW - 60 }), false),
                 "cleared 1m ago")
})

test("the tooltip names the sessions that need you, then the finished ones", () => {
    const done = session("done", "ready")
    const all = report(done, session("asks", "needs_input", { waiting_for: "permission prompt" }), session("other", "ready"))
    const lines = (seen, showActivity) => Fmt.tooltip(all, NOW, "", showActivity, seen).split("\n").slice(2)
    assert.deepEqual(lines({ [Fmt.seenKey(done)]: true }, true), ["Needs you: asks (permission prompt)", "Finished: other"])
    assert.deepEqual(lines({}, false), [])
})
