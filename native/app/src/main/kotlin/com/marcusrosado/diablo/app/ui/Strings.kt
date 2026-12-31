package com.marcusrosado.diablo.app.ui

import com.marcusrosado.diablo.core.room.Group
import com.marcusrosado.diablo.core.room.Shade
import com.marcusrosado.diablo.core.room.Stand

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
    const val calendar = "Calendar"
    const val groceries = "Groceries"
    const val tomorrow = "Tomorrow"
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
        const val noApp = "No app can open this file"
        fun remove(name: String) = "Remove $name"
    }

    object Voice {
        const val dictate = "Dictate"
        const val listening = "Listening"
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
        const val exercise = "Search exercises"
        const val sets = "Sets"
        const val reps = "Reps"
        const val seconds = "Seconds"
        const val weight = "Weight"
        const val rest = "Rest day"
        const val empty = "No sets yet"
        const val fewer = "Less"
        const val more = "More"
        val effort = listOf("easy" to "Easy", "normal" to "Good", "hard" to "Hard")
        val kinds = listOf("total" to "Total", "added" to "Added", "assisted" to "Assisted")
        fun lastTime(sets: String) = "Last time: $sets"
        fun setNumber(n: Int) = "Set $n"
        fun count(n: Int) = if (n == 1) "1 set" else "$n sets"
        fun unit(n: Int) = if (n == 1) "set" else "sets"
        fun minutes(n: Int) = if (n < 60) "$n min" else if (n % 60 == 0) "${n / 60} h" else "${n / 60} h ${n % 60} min"
        fun weekOf(day: String) = "Week of $day"
        fun since(change: String, day: String) = if (change == "0") "Same as $day" else "$change since $day"
    }

    object Food {
        val nutrients = mapOf(
            "protein_g" to "Protein", "carbs_g" to "Carbs", "fat_g" to "Fat", "saturated_fat_g" to "Saturated fat", "fibre_g" to "Fibre", "sugar_g" to "Sugar", "salt_g" to "Salt",
            "calcium_mg" to "Calcium", "iron_mg" to "Iron", "potassium_mg" to "Potassium", "vitamin_c_mg" to "Vitamin C", "creatine_g" to "Creatine",
        )
        const val eaten = "Eaten"
        const val burned = "Burned"
        const val deficit = "Deficit"
        const val surplus = "Surplus"
        const val even = "Even"
        fun soFar(word: String) = "$word so far"
        fun judged(word: String) = if (word.startsWith(even)) "kcal, ${word.lowercase()}" else "kcal ${word.lowercase()}"
        fun usually(now: String, full: String) = "$now of about $full kcal"
        fun of(aim: String) = "of $aim"
        const val enough = "Get enough"
        const val under = "Stay under"
        fun until(clock: String) = "by $clock"
        const val nothing = "Nothing logged"
        const val incomplete = "Incomplete"
        const val burnedPart = "Burned calories incomplete"
        const val energy = "Energy"
        const val rest = "Other nutrients"
        const val placeholder = "What you ate"
        const val log = "Log"
        const val logIt = "Log meal"
        const val photo = "Take photo"
        const val choose = "Choose photos"
        const val note = "Add a note"
        const val estimate = "Estimate"
        fun removePhoto(n: Int) = "Remove photo $n"
        fun most(n: Int) = if (n == 1) "One photo per meal" else "Up to $n photos per meal"
        const val tooBig = "Those photos are too big. Try fewer."
        const val photosOff = "Photo logging is off. Turn it on in Settings."
        const val sendFailed = "Upload failed. Try again."
        const val cameraRefused = "Please allow the camera, sir."
        const val cameraSettings = "Allow the camera in phone settings, sir."
        const val scan = "Scan a product"
        const val looking = "Looking at the plate"
        const val estimating = "Estimating"
        const val addFood = "Add food"
        const val foodName = "Food name"
        const val weight = "Weight"
        const val what = "Meal"
        const val twin = "Possible duplicate"
        const val keepBoth = "Keep both"
        const val reestimate = "Estimate nutrients"
        const val noFood = "I don't see any food there, sir."
        const val photoFailed = "Couldn't read that photo. Try again."
        const val earlier = "Week before"
        const val later = "Next week"
        const val lost = "lost a week"
        const val gained = "gained a week"
        const val steady = "Holding steady"
        const val rough = "Rough guess, few days"
        const val pace = "At this pace"
        fun kg(n: String) = "About $n kg"
        fun rests(what: String, days: Int) = "$what a day over $days full ${if (days == 1) "day" else "days"}"
        fun atLeast(v: String) = "At least $v"
        fun atMost(v: String) = "At most $v"
        fun of(share: Int) = "$share%"
    }

    object Glance {
        const val work = "Work"
        const val nothing = "Nothing set"
        fun more(n: Int) = "$n more"
        fun inTime(time: String) = "in $time"
        const val now = "Now"
        val states = mapOf("failed" to "Failed", "done" to "Done", "waiting" to "Needs you", "queued" to "Queued")
    }

    object Remind {
        const val empty = "Nothing set, sir."
        const val held = "When you are home"
        const val cancel = "Cancel reminder"
    }

    object Alerts {
        const val title = "Notifications"
        const val off = "Notifications are off"
        const val turnOn = "Turn on"
        const val payoff = "Reminders reach you with the app closed"
        const val ready = "Reminders will reach you here, sir"
        const val cost = "Android shows a silent notification while I listen."
        const val refused = "Android is blocking notifications. Allow them in phone settings."
        const val sample = "Water the plants"
        val sampleAnswers = listOf("Done, tick off the reminder", "Remind me in 10 minutes", "Dismiss the reminder")
    }

    object Dates {
        const val empty = "Nothing planned, sir."
        const val free = "Nothing planned"
        const val past = "Past days are not kept"
        const val far = "Too far ahead to know"
        const val earlier = "Previous month"
        const val later = "Next month"
        const val today = "Back to today"
        const val study = "Study plan"
        const val real = "Real plan"
        const val short = "Missing"
        const val owed = "Still to place"
        const val optional = "Optional"
        const val retake = "Retake"
        const val unconfirmed = "Unconfirmed"
        val kinds = mapOf("exam" to "Exam", "deadline" to "Deadline", "event" to "Event")
        val stands = mapOf(Stand.PASSED to "Passed", Stand.ENROLLED to "Enrolled", Stand.PLANNED to "Planned", Stand.FAILED to "Failed", Stand.UNPLACED to "Not placed")
        fun ects(n: String) = "$n ECTS"
        fun passedOf(total: String?) = if (total == null) "ECTS passed" else "of $total ECTS passed"
        fun grade(g: String) = "Grade $g"
        fun range(from: String, to: String) = "$from to $to"
        fun until(day: String) = "Until $day"
    }

    object Shop {
        const val empty = "Nothing to buy, sir."
        const val buy = "To buy"
        const val toBuy = "to buy"
        const val bought = "Bought"
        const val clear = "Put away"
        const val often = "Often bought"
        const val home = "At home"
        const val used = "Used up"
        const val tossed = "Thrown away"
        const val placeholder = "Add an item"
        const val add = "Add"
        fun remove(name: String) = "Remove $name"
    }

    object Pack {
        const val amount = "Amount"
        const val scan = "Scan a product"
        const val product = "Log a product"
        const val label = "Nutrition label"
        const val payoff = "Scan a package to log its nutrients."
        const val allow = "Allow camera"
        const val settings = "Open settings"
        const val code = "Barcode number"
        const val find = "Find"
        const val take = "Take label photo"
        const val choose = "Choose label photo"
        const val byHand = "Type it in"
        const val finding = "Finding the product"
        const val reading = "Reading the label"
        val trouble = mapOf(
            "no_code" to "That code has no product number in it.", "wrong_code" to "That is not a valid product number.", "missing" to "I don't know this product yet.",
            "own" to "This is the shop's own code, so I can't look it up.", "offline" to "I can't reach the product database.", "busy" to "The product database is busy. Try again in a minute.",
        )
        const val failed = "That didn't work. Try again."
        const val unseen = "I couldn't look at that photo just now."
        const val unreadable = "I couldn't read a nutrition label in that photo."
        const val whose = "Which product does this nutrition label belong to?"
        const val name = "Name"
        const val brand = "Brand"
        const val unnamed = "Unnamed product"
        val per = listOf("g" to "Per 100 g", "ml" to "Per 100 ml", "serving" to "Per serving")
        const val serving = "Serving size"
        const val pack = "Pack size"
        val units = mapOf("serving" to "Servings", "g" to "g", "ml" to "ml", "pack" to "Packs")
        fun missing(names: String) = "Missing: $names"
        fun logged(at: String) = "You already logged this at $at."
        const val log = "Log"
        const val again = "Log again"
        const val edit = "Edit product"
        const val torch = "Light"
    }

    object Learn {
        val shades = mapOf(Shade.GREEN to "Green", Shade.YELLOW to "Yellow", Shade.RED to "Red", Shade.NEW to "New")
        fun ask(kind: String, language: String) = when (kind) {
            "mean" -> "What does this mean?"
            "repeat" -> "Repeat after me"
            "say" -> "Say it in $language"
            else -> "Answer in $language"
        }
        const val start = "Start"
        const val stop = "Stop"
        const val resume = "Resume"
        const val last = "Last session"
        const val said = "What was said"
        const val words = "Words"
        const val tones = "Words to practise"
        const val hint = "Hint"
        const val unknown = "Don't know"
        const val placeholder = "Type an answer"
        const val answer = "Answer"
        const val empty = "No practice yet, sir."
        const val right = "right"
        const val missed = "missed"
        const val settings = "Practice settings"
        const val listening = "Listening"
        const val speaking = "Speaking"
        const val handsFree = "Hands free"
        const val language = "Language"
        const val length = "Questions"
        const val level = "Level"
        const val kinds = "Question types"
        const val endless = "No limit"
        const val yours = "Your pitch"
        const val play = "Play"
        const val all = "All"
        fun model(standard: String?) = if (standard == null) "Target pitch" else "$standard pitch"
        fun playOne(what: String) = "Play $what"
        val off = mapOf("no fall" to "Voice stayed up", "fall" to "Fell by mistake", "early" to "Fell too soon", "late" to "Fell too late", "short" to "Held too short", "long" to "Held too long", "stress" to "Beat pushed too hard")
        val better = mapOf("better" to "All right now", "right" to "All right now", "closer" to "Closer than before")
        fun question(n: Int, of: Int?) = if (of == null) "Question $n" else "Question $n of $of"
        fun moved(from: String, to: String) = "$from to $to"
        fun days(n: Int, need: Int) = "$n of $need days"
        fun more(n: Int) = "Show $n more"
        fun minutes(n: Int) = if (n < 1) "under a minute" else "$n min"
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
        const val food = "Track what you eat and burn"
        const val train = "Log your workouts"
        const val learn = "Practise Japanese every day"
        const val next = "Next"
        const val skip = "Skip"
        const val start = "Get started"
        const val close = "Close introduction"
        const val again = "Show introduction"
        const val sampleAsk = "Move my dentist to Thursday"
        const val sampleReply = "Done, sir. Thursday at 14:30."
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
