package com.marcusrosado.diablo.core.chat

data class Span(val text: String, val bold: Boolean = false, val italic: Boolean = false, val strike: Boolean = false, val code: Boolean = false, val link: String? = null) {
    fun sameLook(o: Span) = bold == o.bold && italic == o.italic && strike == o.strike && code == o.code && link == o.link
}

sealed interface Md {
    data class Paragraph(val spans: List<Span>, val quote: Boolean) : Md
    data class Heading(val level: Int, val spans: List<Span>) : Md
    data class Item(val ordered: Boolean, val n: Int, val depth: Int, val checked: Boolean?, val spans: List<Span>, val quote: Boolean) : Md
    data class Code(val lang: String, val text: String) : Md
    data class Table(val head: List<List<Span>>, val rows: List<List<List<Span>>>) : Md
    data object Rule : Md
}

private val FENCE = Regex("""^\s*(`{3,}|~{3,})\s*([\w+#.-]*)[^`]*$""")
private val HEADING = Regex("""^(#{1,6})\s+(.*?)\s*#*\s*$""")
private val RULE = Regex("""^\s{0,3}([-*_])(\s*\1){2,}\s*$""")
private val ITEM = Regex("""^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$""")
private val CHECK = Regex("""^\[([ xX])]\s+(.*)$""")
private val TABLE_SEP = Regex("""^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$""")
private val QUOTE = Regex("""^\s{0,3}>\s?""")
private val DASHES = Regex("""^\s*-+\s*$""")
private val LINK = Regex("""^\[([^\]]+)]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)""")
private val IMAGE = Regex("""^!\[([^\]\n]*)]\(\s*(?:<([^>\n]+)>|((?:[^()\n]|\([^()\n]*\))*?))(?:\s+"[^"\n]*")?\s*\)""")
private val AUTO = Regex("""^https?://[^\s<>()]+[^\s<>().,;:!?'"]""")
private const val ESCAPED = "\\`*_[]()#+-.!|~<>"

private fun cells(row: String): List<String> {
    val t = row.trim().removePrefix("|").removeSuffix("|")
    val out = mutableListOf(StringBuilder())
    var k = 0
    while (k < t.length) {
        if (t[k] == '\\' && t.getOrNull(k + 1) == '|') out.last().append(t[++k]) else if (t[k] == '|') out += StringBuilder() else out.last().append(t[k])
        k++
    }
    return out.map { it.toString().trim() }
}

fun parse(source: String): List<Md> {
    val lines = source.replace("\r\n", "\n").replace('\r', '\n').split("\n")
    val out = ArrayList<Md>()
    val para = ArrayList<String>()
    var paraQuote = false
    fun flush() {
        if (para.isNotEmpty()) out += Md.Paragraph(inline(para.joinToString("\n")), paraQuote)
        para.clear()
    }
    var i = 0
    while (i < lines.size) {
        val raw = lines[i]
        val quote = QUOTE.find(raw) != null
        val line = if (quote) raw.replace(QUOTE, "") else raw
        val fence = FENCE.find(line)
        val heading = HEADING.find(line)
        val next = lines.getOrNull(i + 1).orEmpty()
        val item = ITEM.find(line)
        when {
            fence != null -> {
                flush()
                val body = ArrayList<String>()
                i++
                while (i < lines.size) {
                    val inner = if (quote) lines[i].replace(QUOTE, "") else lines[i]
                    if (inner.trim().startsWith(fence.groupValues[1])) break
                    body += inner
                    i++
                }
                out += Md.Code(fence.groupValues[2], body.joinToString("\n"))
            }
            line.isBlank() -> flush()
            heading != null -> {
                flush()
                out += Md.Heading(heading.groupValues[1].length, inline(heading.groupValues[2]))
            }
            RULE.matches(line) && !(para.isNotEmpty() && DASHES.matches(line)) -> {
                flush()
                out += Md.Rule
            }
            '|' in line && '|' in next && '-' in next && TABLE_SEP.matches(next) -> {
                flush()
                val head = cells(line).map(::inline)
                val rows = ArrayList<List<List<Span>>>()
                i += 2
                while (i < lines.size && '|' in lines[i] && lines[i].isNotBlank()) rows += cells(lines[i++]).map(::inline)
                i--
                out += Md.Table(head, rows)
            }
            item != null -> {
                flush()
                val (indent, marker, words) = item.destructured
                val ordered = marker[0].isDigit()
                val check = CHECK.find(words)
                out += Md.Item(
                    ordered, if (ordered) marker.dropLast(1).toIntOrNull() ?: 1 else 0, indent.replace("\t", "  ").length / 2,
                    check?.let { it.groupValues[1] != " " }, inline(check?.groupValues?.get(2) ?: words), quote,
                )
            }
            else -> {
                val last = out.lastOrNull()
                if (para.isEmpty() && last is Md.Item && line[0].isWhitespace()) {
                    out[out.lastIndex] = last.copy(spans = last.spans + Span(" ") + inline(line.trim()))
                } else {
                    if (para.isNotEmpty() && quote != paraQuote) flush()
                    if (para.isEmpty()) paraQuote = quote
                    para += line.trim()
                }
            }
        }
        i++
    }
    flush()
    return out
}

private val TABLE_BEGUN = Regex("""(^|\n)\|[^\n]*(\n\|?[-:| ]*(\n[| ]*)?)?$""")
private val OPEN_LINK = Regex("""!?\[([^\]\n]*)]\([^)\n]*$""")
private val INLINE_CODE = Regex("`[^`]*`")
private val FENCES = Regex("""(?m)^\s*(```|~~~)""")

fun steady(source: String): String {
    val text = source.replace(TABLE_BEGUN, "")
    if (FENCES.findAll(text).count() % 2 == 1) return text
    val start = text.lastIndexOf('\n') + 1
    var line = text.substring(start).replace(OPEN_LINK, "$1")
    if (line.count { it == '`' } % 2 == 1) line = if (line.endsWith("`")) line.dropLast(1) else "$line`"
    else if (line.replace(INLINE_CODE, "").windowed(2).count { it == "**" } % 2 == 1) line = if (line.endsWith("**")) line.dropLast(2) else line.trimEnd() + "**"
    return text.substring(0, start) + line
}

fun inline(text: String): List<Span> {
    val out = ArrayList<Span>()
    walk(text, Span(""), out)
    val merged = ArrayList<Span>()
    for (s in out) {
        if (s.text.isEmpty()) continue
        val last = merged.lastOrNull()
        if (last != null && last.sameLook(s)) merged[merged.lastIndex] = last.copy(text = last.text + s.text) else merged += s
    }
    return merged
}

private fun word(c: Char?) = c != null && (c.isLetterOrDigit() || c.code in 0xC0..0xFFFF)

private fun walk(text: String, style: Span, out: MutableList<Span>) {
    val buf = StringBuilder()
    fun flush() {
        if (buf.isNotEmpty()) out += style.copy(text = buf.toString())
        buf.clear()
    }
    var i = 0
    while (i < text.length) {
        val c = text[i]
        if (c == '\\' && i + 1 < text.length && text[i + 1] in ESCAPED) {
            buf.append(text[i + 1])
            i += 2
            continue
        }
        if (c == '`') {
            var run = 1
            while (text.getOrNull(i + run) == '`') run++
            val marker = "`".repeat(run)
            val end = text.indexOf(marker, i + run)
            if (end > i) {
                flush()
                val inner = text.substring(i + run, end)
                out += style.copy(text = if (inner.length > 2 && inner.startsWith(" ") && inner.endsWith(" ")) inner.drop(1).dropLast(1) else inner, code = true)
                i = end + run
            } else {
                buf.append(marker)
                i += run
            }
            continue
        }
        val pair = listOf("**", "__", "~~").firstOrNull { text.startsWith(it, i) }
        if (pair != null) {
            val end = text.indexOf(pair, i + 2)
            if (end > i + 2) {
                flush()
                walk(text.substring(i + 2, end), if (pair == "~~") style.copy(strike = true) else style.copy(bold = true), out)
                i = end + 2
                continue
            }
        }
        val after = text.getOrNull(i + 1)
        if ((c == '*' || (c == '_' && !word(text.getOrNull(i - 1)))) && after != null && after != ' ' && after != c) {
            val end = (i + 1 until text.length).firstOrNull { k -> text[k] == c && text[k - 1] != ' ' && (c == '*' || !word(text.getOrNull(k + 1))) } ?: -1
            if (end > i + 1) {
                flush()
                walk(text.substring(i + 1, end), style.copy(italic = true), out)
                i = end + 1
                continue
            }
        }
        if (c == '!' && after == '[') {
            val m = IMAGE.find(text.substring(i))
            if (m != null) {
                flush()
                val src = m.groupValues[2].ifEmpty { m.groupValues[3] }
                val shown = m.groupValues[1].trim().ifEmpty { src.split('?', '#')[0].substringAfterLast('/').ifEmpty { src } }
                out += style.copy(text = shown, link = if (src.startsWith("http://") || src.startsWith("https://")) src else style.link)
                i += m.value.length
                continue
            }
        }
        if (c == '[') {
            val m = LINK.find(text.substring(i))
            if (m != null) {
                flush()
                walk(m.groupValues[1], style.copy(link = m.groupValues[2]), out)
                i += m.value.length
                continue
            }
        }
        if (c == 'h' && style.link == null && !word(text.getOrNull(i - 1)) && text.startsWith("http", i)) {
            val m = AUTO.find(text.substring(i))
            if (m != null) {
                flush()
                out += style.copy(text = m.value, link = m.value)
                i += m.value.length
                continue
            }
        }
        buf.append(c)
        i++
    }
    flush()
}

private fun words(spans: List<Span>) = spans.joinToString("") { it.text }

fun plain(source: String): String = parse(source).map { b ->
    when (b) {
        is Md.Paragraph -> words(b.spans)
        is Md.Heading -> words(b.spans)
        is Md.Item -> words(b.spans)
        is Md.Code -> b.text
        is Md.Table -> b.head.joinToString(" ", transform = ::words)
        Md.Rule -> ""
    }.replace(Regex("\\s+"), " ").trim()
}.filter { it.isNotEmpty() }.joinToString("\n")
