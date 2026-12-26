package com.marcusrosado.diablo.app.chat

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.mutableStateMapOf
import com.marcusrosado.diablo.core.engine.Engine
import com.marcusrosado.diablo.core.hub.Attached
import com.marcusrosado.diablo.core.hub.ReplyLink
import com.marcusrosado.diablo.core.json
import java.io.File
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.serializer

@Immutable
@Serializable
data class Draft(val text: String = "", val files: List<Attached> = emptyList(), val reply: ReplyLink? = null) {
    val empty: Boolean get() = text.isBlank() && files.isEmpty()
}

enum class Refused { TOO_BIG, EMPTY, TOO_MANY }

class Drafts(private val context: Context, private val engine: Engine, dir: File, private val scope: CoroutineScope = MainScope()) {
    private val file = File(dir, "drafts.json")
    private val how = MapSerializer(String.serializer(), Draft.serializer())
    private val held = mutableStateMapOf<String, Draft>()
    private var saving: Job? = null

    init {
        val kept = runCatching { json.decodeFromString(how, file.readText()) }.getOrNull().orEmpty()
        kept.forEach { (section, d) -> held[section] = d.copy(files = d.files.filter { f -> f.local?.let { File(it).exists() } == true }) }
        engine.sweep(held.values.flatMap { d -> d.files.mapNotNull { f -> f.local?.let { File(it).name } } }.toSet())
    }

    operator fun get(section: String): Draft = held[section] ?: Draft()

    fun change(section: String, how: (Draft) -> Draft) {
        held[section] = how(get(section))
        save()
    }

    private fun save() {
        saving?.cancel()
        saving = scope.launch {
            delay(300)
            val now = json.encodeToString(how, held.toMap())
            withContext(Dispatchers.IO) {
                file.parentFile?.mkdirs()
                file.writeText(now)
            }
        }
    }

    fun take(section: String): Draft {
        val d = get(section)
        change(section) { Draft() }
        return d
    }

    fun drop(section: String, file: Attached) {
        change(section) { d -> d.copy(files = d.files - file) }
        file.local?.let { File(it).delete() }
    }

    suspend fun add(section: String, uris: List<Uri>): Refused? {
        var refused: Refused? = null
        for (uri in uris) {
            if (get(section).files.size >= MOST) return Refused.TOO_MANY
            val copy = withContext(Dispatchers.IO) { copy(uri) } ?: continue
            when {
                copy.size > BYTES -> refused = Refused.TOO_BIG
                copy.size == 0L -> refused = Refused.EMPTY
                else -> {
                    change(section) { it.copy(files = it.files + copy) }
                    continue
                }
            }
            copy.local?.let { File(it).delete() }
        }
        return refused
    }

    private fun copy(uri: Uri): Attached? = runCatching {
        val resolver = context.contentResolver
        val named = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        val name = named?.ifBlank { null } ?: uri.lastPathSegment?.substringAfterLast('/') ?: "file"
        val at = engine.copyFor(name)
        resolver.openInputStream(uri)!!.use { from -> at.outputStream().use { to -> from.copyTo(to) } }
        Attached("", name, at.length(), resolver.getType(uri).orEmpty(), at.path)
    }.getOrNull()

    companion object {
        const val MOST = 8
        const val BYTES = 20L * 1024 * 1024
    }
}
