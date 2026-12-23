package com.marcusrosado.diablo.assist

/** The screenshot of a session, sent ahead of his line once he has begun to speak: a session he closes again sends nothing. */
class Shots {
  private var shot: Picture? = null
  private var speaks = false
  private var gone = false

  /** A new session. */
  @Synchronized
  fun fresh() {
    shot = null
    speaks = false
    gone = false
  }

  /** The screenshot is there. Returns it when it is to go now. */
  @Synchronized
  fun take(picture: Picture): Picture? {
    shot = picture
    return due()
  }

  /** He has begun to say a line. Returns the screenshot when it is to go now. */
  @Synchronized
  fun spoke(): Picture? {
    speaks = true
    return due()
  }

  /** The line is on its way, and the screenshot with it. */
  @Synchronized
  fun sent() {
    gone = true
  }

  private fun due(): Picture? {
    if (gone || !speaks) return null
    return shot?.also { gone = true }
  }
}
