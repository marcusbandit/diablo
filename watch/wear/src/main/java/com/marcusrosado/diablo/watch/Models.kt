package com.marcusrosado.diablo.watch

import org.json.JSONArray
import org.json.JSONObject

private fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }

private fun JSONObject.text(key: String): String? = if (isNull(key)) null else optString(key).ifBlank { null }

/** One line of the main conversation: his, or Diablo's or Milim's. */
data class Line(
    val id: Long,
    val mine: Boolean,
    val text: String,
    val ts: Long,
    val persona: String?,
) {
    companion object {
        fun list(raw: JSONArray?): List<Line> = raw.objects().mapNotNull { o ->
            val role = o.optString("role")
            if (role != "user" && role != "assistant") return@mapNotNull null
            val meta = o.optJSONObject("meta")
            if (meta?.has("superseded_by") == true && !meta.isNull("superseded_by")) return@mapNotNull null
            val text = Plain.of(o.optString("text"))
            if (text.isBlank()) return@mapNotNull null
            Line(
                o.optLong("id"),
                role == "user",
                text,
                o.optLong("ts"),
                o.text("persona") ?: meta?.text("persona"),
            )
        }
    }
}

data class Option(val label: String, val description: String)

/**
 * Something that waits on him: a question Diablo asked (answered through the questions API), or a
 * waiting task card whose ask is answered with a line to Diablo, the way the phone app does it.
 */
data class Ask(
    val id: String,
    val header: String,
    val question: String,
    val options: List<Option>,
    val recommended: Int?,
    val multi: Boolean,
    val words: Boolean,
    val task: String? = null,
) {
    companion object {
        fun question(o: JSONObject): Ask? {
            val id = o.text("id") ?: return null
            if (o.optString("state", "pending") != "pending") return null
            if (o.optString("conv").startsWith("web-")) return null
            val options = o.optJSONArray("options").objects().map {
                Option(it.optString("label"), it.optString("description"))
            }.filter { it.label.isNotBlank() }
            val rec = if (o.isNull("recommended") || !o.has("recommended")) null else o.optInt("recommended", -1).takeIf { it >= 0 }
            return Ask(
                id,
                o.optString("header"),
                Plain.of(o.optString("question")),
                options,
                rec,
                o.optBoolean("multi"),
                o.optBoolean("allow_text") || options.isEmpty(),
            )
        }

        fun questions(raw: JSONArray?): List<Ask> = raw.objects().mapNotNull { question(it) }

        fun tasks(raw: JSONArray?): List<Ask> = raw.objects().mapNotNull { t ->
            if (t.optString("state") != "waiting") return@mapNotNull null
            val ask = t.optJSONObject("ask") ?: return@mapNotNull null
            val kept = ask.optJSONArray("options").objects().filter { it.optString("label").isNotBlank() }
            val options = kept.map { Option(it.optString("label"), it.optString("description")) }
            val rec = kept.indexOfFirst { it.optBoolean("recommended") }.takeIf { it >= 0 }
            Ask(
                "task-" + t.optString("id"),
                ask.optString("header").ifBlank { t.optString("title") },
                Plain.of(ask.optString("question")),
                options,
                rec,
                ask.optBoolean("multi"),
                true,
                task = t.optString("title").ifBlank { "the task" },
            )
        }
    }
}

data class Reminder(val id: String, val text: String, val next: String?, val due: String?) {
    companion object {
        fun list(raw: JSONArray?): List<Reminder> = raw.objects().map {
            Reminder(it.optString("id"), it.optString("text"), it.text("next_local"), it.text("next_due_utc"))
        }
    }
}

/** What a turn gave back: his answer, who gave it, and a question he asked in it, if any. */
data class Reply(val text: String, val persona: String?, val ask: Ask?) {
    companion object {
        fun from(o: JSONObject): Reply {
            val ask = o.optJSONArray("objects").objects()
                .firstOrNull { it.optString("kind") == "question" }
                ?.let { Ask.question(it) }
            return Reply(Plain.of(o.optString("reply")), o.text("persona"), ask)
        }
    }
}
