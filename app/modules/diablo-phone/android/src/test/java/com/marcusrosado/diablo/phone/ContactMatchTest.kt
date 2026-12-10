package com.marcusrosado.diablo.phone

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ContactMatchTest {
  private fun entry(contact: Long, name: String, number: String, kind: String = "mobile", primary: Boolean = false) =
    ContactMatch.Entry(contact, name, number, kind, primary, kind == "mobile")

  private val book = listOf(
    entry(1, "Katrine 🌻", "+45 00 00 00 01"),
    entry(2, "Sam Example", "+45 00 00 00 02"),
    entry(3, "Mikkel Example", "+45 00 00 00 03"),
  )

  private fun called(result: ContactMatch.Result) = (result as ContactMatch.Result.One).entry

  @Test
  fun everySpellingOfOneNameFindsTheSavedOne() {
    for (said in listOf("Katrine", "Catrine", "Katrina", "Catrina", "katrine")) {
      assertEquals(said, 1L, called(ContactMatch.find(book, said)).contact)
    }
  }

  @Test
  fun aLeadingChSoundsAsK() {
    val people = listOf(entry(1, "Kristoffer Example", "01"), entry(2, "Sam Example", "02"))
    assertEquals(1L, called(ContactMatch.find(people, "Christoffer")).contact)
    assertEquals(1L, called(ContactMatch.find(people, "Christopher")).contact)
  }

  @Test
  fun anExactSpellingWinsOverOneThatSoundsTheSame() {
    val people = listOf(entry(1, "Katrine", "01"), entry(2, "Catrine Example", "02"))
    assertEquals(2L, called(ContactMatch.find(people, "Catrine")).contact)
    assertEquals(1L, called(ContactMatch.find(people, "Katrine")).contact)
  }

  @Test
  fun aMidWordChIsNeverCalledAsAK() {
    assertTrue(ContactMatch.find(book, "Michelle") is ContactMatch.Result.Several)
  }

  @Test
  fun noMatchIsNone() {
    assertEquals(ContactMatch.Result.None, ContactMatch.find(book, "Robin"))
    assertEquals(ContactMatch.Result.None, ContactMatch.find(book, ""))
  }

  @Test
  fun aSurnameSharedByTwoAsksWhich() {
    val found = ContactMatch.find(book, "Example")
    assertTrue(found is ContactMatch.Result.Several)
    assertEquals(listOf(2L, 3L), (found as ContactMatch.Result.Several).options.map { it.contact })
  }

  @Test
  fun bothWordsMustFit() {
    assertEquals(2L, called(ContactMatch.find(book, "Sam Example")).contact)
  }

  @Test
  fun oneContactWithSeveralNumbersPrefersThePrimaryThenTheMobile() {
    val home = entry(1, "Sam Example", "+45 00 00 00 10", "home")
    val mobile = entry(1, "Sam Example", "+45 00 00 00 11", "mobile")
    val work = entry(1, "Sam Example", "+45 00 00 00 12", "work")
    assertEquals(mobile, called(ContactMatch.find(listOf(home, mobile, work), "Sam")))
    val primary = work.copy(primary = true)
    assertEquals(primary, called(ContactMatch.find(listOf(home, mobile, primary), "Sam")))
    assertTrue(ContactMatch.find(listOf(home, work), "Sam") is ContactMatch.Result.Several)
  }

  @Test
  fun theSameNumberSavedTwiceIsOneChoice() {
    val a = entry(1, "Sam Example", "+45 00 00 00 11")
    val b = entry(1, "Sam Example", "00000011")
    assertEquals(a, called(ContactMatch.find(listOf(a, b), "Sam")))
  }

  @Test
  fun aPickedNumberIsCalledOnlyWhenItBelongsToTheName() {
    val people = listOf(entry(1, "Sam Example", "+45 00 00 00 21"), entry(2, "Sam Other", "+45 00 00 00 22"))
    assertEquals(2L, called(ContactMatch.find(people, "Sam", "00000022")).contact)
    assertEquals(ContactMatch.Result.None, ContactMatch.find(people, "Sam", "00000099"))
  }

  @Test
  fun aNameThatIsOnlyNearIsAskedAboutNotCalled() {
    val people = listOf(entry(1, "Peter Example", "01"))
    assertTrue(ContactMatch.find(people, "Petra") is ContactMatch.Result.Several)
  }
}
