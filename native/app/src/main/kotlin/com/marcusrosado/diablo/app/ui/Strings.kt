package com.marcusrosado.diablo.app.ui

import com.marcusrosado.diablo.core.room.Group

object S {
    const val back = "Back"
    const val close = "Close"
    const val send = "Send"
    const val retry = "Try again"
    const val remove = "Remove"
    const val save = "Save"
    const val cancel = "Cancel"
    const val done = "Done"
    const val menuOpen = "Open menu"
    const val offline = "I can't reach the hub, sir."
    const val meals = "Meals"
    const val workout = "Workout"
    const val japanese = "Japanese"
    const val settings = "Settings"
    const val reminders = "Reminders"
    const val needs = "Needs you"

    fun needs(n: Int) = if (n == 1) "1 needs you" else "$n need you"

    object Link {
        const val unpaired = "We haven't met on this phone, sir."
        const val refused = "The hub stopped knowing this phone, sir."
        const val offline = "I can't reach the hub, sir."
        const val reconnect = "Reconnect"
    }

    object Chat {
        const val greeting = "How may I help, sir?"
        const val latest = "Scroll to latest"
        const val fresh = "New"
        const val receipt = "Got it, after this step."
        const val notSent = "Not sent"
        const val waiting = "Waiting for connection"
        const val queued = "Queued"
        const val reply = "Reply"
        const val copy = "Copy"
        const val readAloud = "Read aloud"
        const val stopTurn = "Stop"
        const val quoted = "Show original message"
        const val cancelReply = "Cancel reply"
        fun talkTo(name: String) = "Talk to $name"
        fun talkAbout(room: String) = "Talk about $room"
    }

    object Attach {
        const val attach = "Attach"
        const val camera = "Camera"
        const val photos = "Photos"
        const val files = "Files"
        const val tooBig = "Over 20 MB"
        const val empty = "Empty file"
        const val tooMany = "Up to 8 per message"
        const val cameraFailed = "Couldn't open the camera"
        const val noApp = "No app opens this file"
        fun remove(name: String) = "Remove $name"
    }

    object Voice {
        const val dictate = "Dictate"
        const val dictateStop = "Stop dictating"
        const val mic = "Please allow the microphone, sir."
        const val aloud = "Read replies aloud"
        const val stopReading = "Stop reading"
    }

    object Agent {
        const val auto = "Automatic"
        const val everyone = "Everyone"
        fun who(name: String) = "Who answers: $name"
    }

    object Ask {
        const val own = "Or say it in your own words"
        const val always = "Always"
        const val open = "Open"
    }

    object Places {
        const val open = "Open in Google Maps"
        fun walk(min: Long) = "$min min walk"
        fun km(km: String) = "$km km"
    }

    object Mail {
        const val open = "Open in Gmail"
        fun due(at: String) = "Due $at"
        fun past(at: String) = "Was due $at"
    }

    object Flight {
        val status = mapOf("on_time" to "On time", "changed" to "Changed", "delayed" to "Delayed", "cancelled" to "Cancelled")
        const val booking = "Booking"
        const val terminal = "Terminal"
        const val gate = "Gate"
        const val seat = "Seat"
    }

    object Train {
        val groups = mapOf(Group.PUSH to "Push", Group.PULL to "Pull", Group.LEGS to "Legs", Group.CORE to "Core", Group.CARDIO to "Cardio", Group.OTHER to "Other")
        const val week = "Last 7 days"
        const val weeks = "Sets a week"
        const val progress = "Best set"
        const val today = "Today"
        const val log = "Log sets"
        const val exercise = "Exercise"
        const val sets = "Sets"
        const val reps = "Reps"
        const val seconds = "Seconds"
        const val weight = "Weight"
        const val rest = "Rest day"
        const val empty = "No sets yet"
        const val fewer = "One less"
        const val more = "One more"
        val effort = listOf("easy" to "Easy", "normal" to "Good", "hard" to "Hard")
        val kinds = listOf("total" to "Total", "added" to "Added", "assisted" to "Assisted")
        fun count(n: Int) = if (n == 1) "1 set" else "$n sets"
        fun unit(n: Int) = if (n == 1) "set" else "sets"
        fun minutes(n: Int) = if (n < 60) "$n min" else if (n % 60 == 0) "${n / 60} h" else "${n / 60} h ${n % 60} min"
        fun weekOf(day: String) = "Week of $day"
        fun since(change: String, day: String) = if (change == "0") "Same as $day" else "$change since $day"
    }

    object Pair {
        const val title = "Pair with your hub"
        const val code = "ABCD-EFGH"
        const val pair = "Pair"
        const val working = "Pairing"
        const val later = "Not now"
        const val paired = "Paired and ready, sir"
        fun ask(host: String) = "Pair with $host?"
        const val notACode = "That is not a pairing code. It looks like ABCD-EFGH."
        const val noHub = "This phone doesn't know your hub yet. Paste the whole pairing link instead."
        const val silent = "No hub answered. Is Tailscale on?"
        const val unknown = "The hub does not know that code. A code lasts ten minutes and works once."
        const val tooMany = "Too many wrong codes. Wait ten minutes, then ask for a new one."
        const val refused = "The hub refused to pair."
    }

    object Welcome {
        const val chat = "Ask anything, hand off tasks"
        const val food = "See what you eat against what you burn"
        const val train = "Watch your training add up"
        const val learn = "Practise Japanese every day"
        const val next = "Next"
        const val start = "Get started"
        const val close = "Close introduction"
        const val again = "Show introduction"
    }

    object Settings {
        const val hub = "Hub"
        const val app = "App"
        const val voice = "Voice"
        const val device = "This phone"
        const val version = "Version"
        const val unpair = "Unpair this phone"
        const val unpairAsk = "Unpair this phone?"
        const val unpairYes = "Unpair"
        const val connected = "Connected"
    }
}
