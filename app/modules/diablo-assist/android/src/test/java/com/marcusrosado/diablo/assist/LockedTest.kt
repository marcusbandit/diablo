package com.marcusrosado.diablo.assist

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LockedTest {
  @Test
  fun onlyALitScreenWithNoLockScreenIsOpen() {
    assertFalse(Locked.of(interactive = true, keyguard = false, device = false))
    assertTrue(Locked.of(interactive = false, keyguard = false, device = false))
    assertTrue(Locked.of(interactive = true, keyguard = true, device = false))
    assertTrue(Locked.of(interactive = true, keyguard = false, device = true))
  }
}
