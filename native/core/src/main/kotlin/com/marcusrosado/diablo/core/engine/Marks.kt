package com.marcusrosado.diablo.core.engine

import kotlinx.serialization.Serializable

@Serializable
data class Mark(val read: Long, val last: Long, val line: Long? = null, val stale: Boolean = false, val share: Boolean = false) {
    val waiting: Boolean get() = last > read
}

enum class From { THEIRS, OWN, OTHER }

data class Arrival(val id: Long, val from: From, val seen: Boolean, val open: Boolean)

data class Facing(val id: Long, val theirs: Boolean)

fun startAt(id: Long) = Mark(read = id, last = id)

private fun arrive(m: Mark, a: Arrival): Mark {
    if (a.id <= m.read) return m
    val had = m.waiting
    if (a.from == From.OWN) {
        val rest = m.last > a.id
        return Mark(a.id, maxOf(m.last, a.id), if (rest) (if (m.line != null && m.line > a.id) m.line else m.last) else null, stale = false, share = true)
    }
    if (a.from != From.THEIRS) return m
    val last = maxOf(m.last, a.id)
    if (a.seen) return if (had) m.copy(last = last) else m.copy(read = a.id, last = last, share = true)
    val fresh = m.line == null || m.stale || (!had && !a.open) || (had && a.id < m.line)
    return m.copy(last = last, line = if (fresh) a.id else m.line, stale = if (fresh) false else m.stale)
}

fun arrived(m: Mark, list: List<Arrival>): Mark = list.sortedBy { it.id }.fold(m, ::arrive)

fun seenTo(m: Mark, id: Long): Mark = if (id > m.read) m.copy(read = id, last = maxOf(m.last, id), share = true) else m

fun said(m: Mark): Mark = if (!m.waiting && m.line == null) m else m.copy(read = m.last, line = null, stale = false, share = m.share || m.waiting)

fun left(m: Mark): Mark = if (m.waiting || m.line == null) m else m.copy(line = null, stale = false)

fun hidden(m: Mark): Mark = if (m.waiting || m.line == null || m.stale) m else m.copy(stale = true)

fun elsewhere(m: Mark, id: Long, theirs: List<Long>): Mark {
    if (id <= m.read) return m
    val line = if (m.line == null || m.line > id) m.line else theirs.filter { it > id }.minOrNull()
    return m.copy(read = id, last = maxOf(m.last, id), line = line, stale = false)
}
