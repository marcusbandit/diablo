package com.marcusrosado.diablo.assist

/** When the steps of one spoken turn came, on the phone's own clock (hub/voicetimes.py names them). The first of each counts. */
class Points(private val clock: () -> Long = System::currentTimeMillis) {
  private val at = LinkedHashMap<String, Long>()

  @Synchronized
  fun mark(name: String, moment: Long = clock()) {
    at.putIfAbsent(name, moment)
  }

  @get:Synchronized
  val all get() = at.toMap()
}
