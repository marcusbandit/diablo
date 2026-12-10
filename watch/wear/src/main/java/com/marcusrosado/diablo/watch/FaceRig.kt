package com.marcusrosado.diablo.watch

import kotlin.random.Random

/**
 * Which of his drawings to show, ported from the desktop orb (presence/Orb.qml): the horns boil
 * through four frames, the eyes ride on the same frame, and the mouth is a layer of its own.
 * Pure logic with no Android in it, so it can be shared and tested.
 */
object FaceRig {
    const val FRAMES = 4
    const val MOUTH_TAKES = 3
    const val BOIL_AWAKE_MS = 250L
    const val BOIL_ASLEEP_MS = 700L
    const val BLINK_MS = 130L
    const val GLIDE_MS = 220
    const val SHIFT = 0.025f

    enum class Mood { Asleep, Resting, Listening, Thinking, Talking, Sorry, Delighted }

    /** The eyes and mouth a mood rests on, and where its eyes wander for a moment. */
    data class Act(val eyes: String, val mouth: String, val glances: List<String>)

    private val ACTS = mapOf(
        Mood.Resting to Act("neutral", "rest", listOf("glance-left", "glance-right", "relaxed")),
        Mood.Listening to Act("wide", "rest", listOf("expectant", "glance-left", "glance-right")),
        Mood.Thinking to Act("thinking", "rest", listOf("glance-left", "glance-right", "judging")),
        Mood.Talking to Act("neutral", "rest", listOf("happy", "relaxed")),
        Mood.Sorry to Act("sorry", "rest", emptyList()),
        Mood.Delighted to Act("happy", "open", emptyList()),
    )

    /** A mood drawn as one whole hand-drawn face instead of horns, eyes and mouth. */
    fun whole(mood: Mood): String? = if (mood == Mood.Asleep) "asleep" else null

    fun act(mood: Mood): Act? = ACTS[mood]

    /** The next boil frame, never the one shown now. */
    fun nextFrame(now: Int, random: Random = Random): Int {
        var next = 1 + random.nextInt(FRAMES - 1)
        if (next >= now) next += 1
        return next
    }

    fun nextTake(now: Int, random: Random = Random): Int {
        var next = 1 + random.nextInt(MOUTH_TAKES - 1)
        if (next >= now) next += 1
        return next
    }

    /** Milliseconds to the next blink: every 2 to 6 seconds. */
    fun blinkGap(random: Random = Random): Long = 2_000L + random.nextLong(4_000L)

    /** Milliseconds to the next chance of a glance. */
    fun glanceGap(random: Random = Random): Long = 1_800L + random.nextLong(3_200L)

    /** How long a glance holds before the eyes come back. */
    fun glanceHold(random: Random = Random): Long = 500L + random.nextLong(600L)

    /** A glance for this mood, or null to stay put this time (a third of the time, or none to pick). */
    fun glance(mood: Mood, random: Random = Random): String? {
        val options = act(mood)?.glances.orEmpty()
        if (options.isEmpty() || random.nextFloat() < 0.35f) return null
        return options[random.nextInt(options.size)]
    }

    /** Where the resting mouth sits, as a share of the face's width: it follows a sideways glance. */
    fun mouthShift(glance: String?): Float = when (glance) {
        "glance-left" -> -SHIFT
        "glance-right" -> SHIFT
        else -> 0f
    }

    /** The eyes to draw now. */
    fun eyes(mood: Mood, glance: String?, blinking: Boolean): String = when {
        blinking -> "closed"
        glance != null -> glance
        else -> act(mood)?.eyes ?: "neutral"
    }

    private val QUIET = listOf("rest", "mid")
    private val SOFT = listOf("mid", "l", "ee", "fv")
    private val LOUD = listOf("open", "oo", "mid", "ee", "open")

    /**
     * The mouth for how loud his voice is this instant, 0 to 1. With no measured track on the
     * watch, the loudness picks how open the shape is and chance picks which one, so a word never
     * holds one drawing.
     */
    fun mouthFor(level: Float, current: String, random: Random = Random): String {
        val pool = when {
            level < 0.12f -> return "rest"
            level < 0.35f -> QUIET
            level < 0.6f -> SOFT
            else -> LOUD
        }
        val next = pool[random.nextInt(pool.size)]
        return if (next == current && pool.size > 1) pool[(pool.indexOf(next) + 1) % pool.size] else next
    }

    /** Every eyes look and mouth shape a mood can reach, so they are ready before they are drawn. */
    fun layersFor(mood: Mood): List<String> {
        val a = act(mood) ?: return emptyList()
        val eyes = (listOf(a.eyes, "closed") + a.glances).distinct().map { "eyes/$it" }
        val mouths = if (mood == Mood.Talking) (QUIET + SOFT + LOUD).distinct() else listOf(a.mouth)
        return eyes + mouths.distinct().map { "mouths/$it" }
    }
}
