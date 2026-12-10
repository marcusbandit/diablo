package com.marcusrosado.diablo.watch

/** Markdown as plain lines for a small screen: tables, code and pictures become a short word. */
object Plain {
    private val fence = Regex("```[\\s\\S]*?(```|$)")
    private val image = Regex("!\\[([^\\]]*)]\\([^)]*\\)")
    private val link = Regex("\\[([^\\]]+)]\\([^)]*\\)")
    private val html = Regex("<[^>]+>")
    private val emphasis = Regex("(\\*\\*|\\*|~~|`)(?=\\S)(.+?)(?<=\\S)\\1")
    private val underline = Regex("(?<!\\w)(__|_)(?=\\S)(.+?)(?<=\\S)\\1(?!\\w)")
    private val heading = Regex("^#{1,6}\\s+")
    private val bullet = Regex("^\\s*([-*+])\\s+")
    private val quote = Regex("^>\\s?")
    private val rule = Regex("^\\s*([-*_]\\s*){3,}$")
    private val tableRow = Regex("^\\s*\\|.*\\|\\s*$")
    private val tableRule = Regex("^\\s*\\|?\\s*:?-{3,}")

    fun of(markdown: String): String {
        var text = fence.replace(markdown) { "[code]" }
        text = image.replace(text) { m -> m.groupValues[1].ifBlank { "[picture]" } }
        text = link.replace(text) { m -> m.groupValues[1] }
        val out = mutableListOf<String>()
        var inTable = false
        for (raw in text.lines()) {
            if (tableRow.matches(raw) || (inTable && tableRule.containsMatchIn(raw))) {
                if (!inTable) out.add("[table]")
                inTable = true
                continue
            }
            inTable = false
            if (rule.matches(raw)) continue
            var line = raw.replace(heading, "").replace(quote, "").replace(bullet, "• ")
            line = html.replace(line, "")
            repeat(2) {
                line = emphasis.replace(line) { m -> m.groupValues[2] }
                line = underline.replace(line) { m -> m.groupValues[2] }
            }
            out.add(line.trimEnd())
        }
        return out.joinToString("\n").replace(Regex("\n{3,}"), "\n\n").trim()
    }
}
