package com.marcusrosado.diablo.core.engine

import java.io.File
import java.util.concurrent.ConcurrentHashMap

interface Disk {
    fun read(key: String): String?
    fun write(key: String, value: String)
    fun remove(key: String)
}

interface Secrets {
    fun get(): String?
    fun set(token: String?)
}

class FileDisk(private val dir: File) : Disk {
    private fun at(key: String) = File(dir, key.map { if (it.isLetterOrDigit() || it in "-_.") it else '_' }.joinToString("") + ".json")

    override fun read(key: String): String? = at(key).takeIf { it.exists() }?.let { runCatching { it.readText() }.getOrNull() }

    @Synchronized
    override fun write(key: String, value: String) {
        dir.mkdirs()
        val part = File(dir, at(key).name + ".part")
        part.writeText(value)
        part.renameTo(at(key))
    }

    override fun remove(key: String) {
        at(key).delete()
    }
}

class MemoryDisk : Disk {
    val held = ConcurrentHashMap<String, String>()
    override fun read(key: String): String? = held[key]
    override fun write(key: String, value: String) {
        held[key] = value
    }

    override fun remove(key: String) {
        held.remove(key)
    }
}

class MemorySecrets(@Volatile var token: String? = null) : Secrets {
    override fun get(): String? = token
    override fun set(token: String?) {
        this.token = token
    }
}
