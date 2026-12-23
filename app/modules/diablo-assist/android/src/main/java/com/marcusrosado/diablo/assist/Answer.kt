package com.marcusrosado.diablo.assist

import java.io.IOException
import java.util.concurrent.LinkedBlockingQueue
import org.json.JSONException
import org.json.JSONObject
import okio.BufferedSource

/**
 * One answer read off the hub on a thread of its own, kept until somebody follows it: the head start reads along
 * long before it is known whether the answer counts.
 */
class Answer(go: (() -> Unit) -> Unit, private val read: (on: (JSONObject) -> Unit) -> HubLink.Reply) {
  private sealed class Item {
    class Line(val line: JSONObject) : Item()
    class Over(val reply: HubLink.Reply) : Item()
    class Failed(val why: Exception) : Item()
  }

  private val items = LinkedBlockingQueue<Item>()

  init {
    go {
      items.put(
        try {
          Item.Over(read { items.put(Item.Line(it)) })
        } catch (e: Exception) {
          Item.Failed(e)
        },
      )
    }
  }

  /** Hands on every line there was and every one that comes, and returns the reply once it is whole. Blocks. */
  fun follow(on: (JSONObject) -> Unit): HubLink.Reply {
    while (true) {
      when (val item = items.take()) {
        is Item.Line -> on(item.line)
        is Item.Over -> return item.reply
        is Item.Failed -> throw item.why
      }
    }
  }

  companion object {
    /**
     * Reads the lines of a streamed turn up to its last, which is returned. One that stops before it, also because the
     * connection broke, is a Wait: the hub answers the same line again under its client id.
     */
    fun lines(source: BufferedSource, on: (JSONObject) -> Unit): JSONObject {
      while (true) {
        val raw = try {
          source.readUtf8Line()
        } catch (_: IOException) {
          null
        } ?: throw HubLink.Wait(Wire.AWAY)
        if (raw.isBlank()) continue
        val line = try {
          JSONObject(raw)
        } catch (_: JSONException) {
          throw HubLink.Wait(Wire.AWAY)
        }
        line.optJSONObject("error")?.let { throw Wire.refused(it.optInt("status"), it.optString("detail")) }
        line.optJSONObject("done")?.let { return it }
        on(line)
      }
    }
  }
}
