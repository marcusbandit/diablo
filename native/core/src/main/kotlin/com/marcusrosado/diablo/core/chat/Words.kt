package com.marcusrosado.diablo.core.chat

object Words {
    const val THINKING = "thinking"
    const val SEP = " · "
    const val QUESTION = "Question"
    const val MAIL = "Mail"
    const val LET_GO = "Let it go"
    const val ANSWERED = "Answered"
    const val EXPIRED = "Expired"
    const val CANCELLED = "Withdrawn"
    const val SUPERSEDED = "Replaced by a newer question"
    const val GONE = "That one is answered already."
    const val CARD = "Card"
    const val YOU = "You"
    const val ALWAYS = "Always"
    const val TODAY = "Today"
    const val YESTERDAY = "Yesterday"

    val weekdays = listOf("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
    val months = listOf("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")

    fun name(persona: String?) = if (persona == "milim") "Milim" else "Diablo"
    fun picked(labels: String) = "You said $labels"
    fun withAlways(labels: String) = if (labels.isEmpty()) ALWAYS else "$labels, always"
    fun forTask(title: String, answer: String) = "About \"$title\": $answer"
    fun attached(names: String) = "Attached: $names"
}
