// SPDX-FileCopyrightText: 2026 pe7ro
// SPDX-License-Identifier: MIT
// Text for the widget. Pure functions over the report that `claude-usage report --json`
// prints; times are epoch seconds, `now` is passed in so every view agrees on it.
.pragma library

// Countdown / age: "4d 3h", "2h 13m", "47m", "<1m"
function duration(seconds) {
    if (seconds === null || seconds === undefined || isNaN(seconds))
        return ""
    var s = Math.max(0, Math.floor(seconds))
    var d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60)
    if (d > 0) return d + "d " + h + "h"
    if (h > 0) return h + "h " + m + "m"
    if (m > 0) return m + "m"
    return "<1m"
}

// A clock time, with the weekday when it isn't today: "16:40", "Mon 09:00"
function when(ts, now) {
    if (ts === null || ts === undefined)
        return "?"
    var d = new Date(ts * 1000)
    var today = new Date(now * 1000)
    if (d.toDateString() === today.toDateString())
        return Qt.formatTime(d, "HH:mm")
    return Qt.formatDateTime(d, "ddd HH:mm")
}

function ago(ts, now) {
    if (ts === null || ts === undefined)
        return ""
    return now - ts < 60 ? "just now" : duration(now - ts) + " ago"
}

function percent(p) {
    return Math.round(p) + "%"
}

// "812k", "1M", "1.5M"
function tokens(n) {
    if (n === null || n === undefined)
        return "?"
    if (n >= 1e6) {
        var m = n / 1e6
        return (m >= 10 || Math.abs(m - Math.round(m)) < 0.05 ? Math.round(m) : m.toFixed(1)) + "M"
    }
    if (n >= 1e3)
        return Math.round(n / 1e3) + "k"
    return String(Math.round(n))
}

// The window has reset since the reading was taken: its usage is unknown until the next
// Claude Code response, so it is shown as reset, never as a made-up 0%.
function isReset(limit, now) {
    return !!limit && (limit.expired || (limit.resets_at !== null && limit.resets_at <= now))
}

// "none" | "normal" | "warn" | "critical"
function level(limit, now, warnAt, criticalAt) {
    if (!limit || isReset(limit, now))
        return "none"
    var p = limit.used_percentage
    return p >= criticalAt ? "critical" : p >= warnAt ? "warn" : "normal"
}

// The two panel lines: large percentage over small time-left.
function compactLines(limit, now) {
    if (!limit)
        return { top: "—", bottom: "no data" }
    if (isReset(limit, now))
        return { top: "—", bottom: "reset" }
    return {
        top: percent(limit.used_percentage),
        bottom: limit.resets_at !== null ? duration(limit.resets_at - now) : ""
    }
}

// How the panel names a limit window other than the 5-hour one: "7d", "spend", "Fable".
function windowTag(name) {
    return name === "seven_day" ? "7d" : name === "spend_limit" ? "spend" : name === "fable" ? "Fable" : ""
}

// What a model's weekly limit is of the 7-day one: "1 of its 50 weekly points".
function weeklyShare(limit, now) {
    if (!limit || isReset(limit, now) || typeof limit.weekly_used !== "number"
            || typeof limit.weekly_allowance !== "number")
        return ""
    return Math.round(limit.weekly_used) + " of its " + Math.round(limit.weekly_allowance) + " weekly points"
}

function limitValue(limit, now) {
    if (!limit) return "—"
    if (isReset(limit, now)) return "reset"
    return percent(limit.used_percentage)
}

function limitDetail(limit, now) {
    if (!limit)
        return "no reading yet"
    if (isReset(limit, now))
        return "reset at " + when(limit.resets_at, now) + " · no reading since"
    var parts = []
    if (limit.resets_at !== null)
        parts.push("resets " + when(limit.resets_at, now) + " · in " + duration(limit.resets_at - now))
    parts.push("as of " + when(limit.as_of, now))
    return parts.join(" · ")
}

function limitSummary(name, limit, now) {
    if (!limit)
        return name + ": no reading yet"
    if (isReset(limit, now))
        return name + ": reset at " + when(limit.resets_at, now)
    var text = name + ": " + percent(limit.used_percentage) + " used"
    if (limit.resets_at !== null)
        text += ", resets " + when(limit.resets_at, now) + " (in " + duration(limit.resets_at - now) + ")"
    return text
}

function tooltip(report, now, error, showActivity, seen) {
    if (error)
        return "Error: " + error
    var limits = report && report.limits ? report.limits : {}
    var lines = [limitSummary("5-hour", limits.five_hour, now), limitSummary("7-day", limits.seven_day, now)]
    if (limits.fable)
        lines.push(limitSummary("Fable", limits.fable, now) + (limits.fable.stale ? " (stale)" : ""))
    if (limits.five_hour && !isReset(limits.five_hour, now))
        lines.push("as of " + when(limits.five_hour.as_of, now))
    if (showActivity)
        needingYou(report, seen).forEach(function (s) {
            lines.push("Needs you: " + s.title + (s.waiting_for ? " (" + s.waiting_for + ")" : ""))
        })
    if (showActivity)
        finished(report, seen).forEach(function (s) { lines.push("Finished: " + s.title) })
    return lines.join("\n")
}

function contextMeasured(ctx) {
    return !!ctx && ctx.used_percentage !== null && ctx.used_percentage !== undefined
}

// The share of the context window in use, the large number on a session row.
function contextValue(ctx) {
    return contextMeasured(ctx) ? percent(ctx.used_percentage) : "—"
}

// Same scale as level() for the plan limits.
function contextLevel(ctx, warnAt, criticalAt) {
    if (!contextMeasured(ctx))
        return "none"
    var p = ctx.used_percentage
    return p >= criticalAt ? "critical" : p >= warnAt ? "warn" : "normal"
}

// No percentage here: the row already shows the used share large.
function contextLine(ctx) {
    if (!ctx || ctx.free_tokens === null || ctx.free_tokens === undefined)
        return "context not measured yet"
    return tokens(ctx.free_tokens) + " free of " + tokens(ctx.size)
}

// "working" | "needs_input" | "ready" | "closed" | "none": what a session row's bar color says.
// "none" when the states are turned off or unknown (claude-usage couldn't ask Claude Code).
function activityLevel(session, showActivity) {
    if (!showActivity || !session)
        return "none"
    if (session.state === "ended")
        return "closed"
    return session.activity || "none"
}

// Closed rows are dimmed. Without the states, so are rows with no response for 30 minutes.
function dimmed(session, showActivity) {
    if (!session || session.state === "ended")
        return true
    if (showActivity && session.live === true)
        return false
    return session.state !== "active"
}

function sessionState(session, now, showActivity, seen) {
    if (session.state === "ended") {
        var word = session.end_reason === "clear" ? "cleared" : "closed"
        return session.ended_at !== null && session.ended_at !== undefined
               ? word + " " + ago(session.ended_at, now) : word
    }
    var age = ago(session.last_response_at, now)
    var activity = showActivity ? session.activity : null
    if (activity === "working")
        return "working"
    if (activity === "needs_input")
        return seen ? "needs you · seen" : "needs you"
    if (activity === "ready")
        return "ready · " + age + (seen ? " · seen" : "")
    return session.state === "idle" ? "idle · " + age : age
}

// Claude Code's `waitingFor` values, as the line under a session that needs you says them.
var waitingForText = {
    "permission prompt": "Waiting for your permission",
    "input needed": "Waiting for your answer",
    "sandbox request": "Waiting for a sandbox decision",
    "worker request": "Waiting on a worker request",
    "dialog open": "A dialog is open",
    "failed": "The task failed"
}

function needsYouLine(session) {
    var why = session.waiting_for
    if (!why)
        return "Waiting for you"
    return waitingForText[why] || "Waiting for: " + why
}

function needsYou(session) {
    return !!session && session.state !== "ended" && session.activity === "needs_input"
}

// Has answered and is ready for the next prompt. A session that never got a prompt, as after
// /clear, is ready too, but has finished nothing: its cost is 0.
function isFinished(session) {
    return !!session && session.state !== "ended" && session.activity === "ready" && session.cost_usd > 0
}

// The sessions the panel badge counts, and a click marks as seen.
function canMarkSeen(session) {
    return needsYou(session) || isFinished(session)
}

// Identifies one wait: a session that waits again after a new response, or for another reason,
// gets a new key and counts again even if the last wait was marked seen.
function seenKey(session) {
    return [session.session_id, session.last_response_at, session.activity, session.waiting_for || ""].join("|")
}

// The sessions that pass `test`, less those marked seen (`seen`: seenKey -> true, or null).
function unseen(report, seen, test) {
    var sessions = report && report.sessions ? report.sessions : []
    return sessions.filter(function (s) { return test(s) && !(seen && seen[seenKey(s)]) })
}

function needingYou(report, seen) {
    return unseen(report, seen, needsYou)
}

function finished(report, seen) {
    return unseen(report, seen, isFinished)
}

// The panel badge: 1 to 9, then "9+".
function badgeText(count) {
    return count > 9 ? "9+" : String(count)
}

function sessionDetail(session) {
    var parts = [contextLine(session.context)]
    if (session.cost_usd)  // null before the first response, 0 until then too
        parts.push("≈ $" + session.cost_usd.toFixed(2))
    if (session.cwd_display)
        parts.push(session.cwd_display)
    return parts.join(" · ")
}
