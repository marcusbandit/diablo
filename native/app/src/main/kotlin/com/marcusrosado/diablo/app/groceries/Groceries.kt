package com.marcusrosado.diablo.app.groceries

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.marcusrosado.diablo.app.LocalDiablo
import com.marcusrosado.diablo.app.room
import com.marcusrosado.diablo.app.ui.*
import com.marcusrosado.diablo.core.chat.Doing
import com.marcusrosado.diablo.core.room.*
import kotlinx.coroutines.delay

private const val STAY_MS = 1_200L
private const val GROW_MS = 300L
private val ROW = 56.dp

@Composable
fun rememberGroceries(): Groceries? {
    val raw = room(GROCERIES, GROCERIES_PATH, GROCERIES).data
    val kept = remember(raw) { readGroceries(raw) }
    return LocalDiablo.current.basket.held ?: kept
}

@Composable
fun Groceries(onBack: () -> Unit) {
    val basket = LocalDiablo.current.basket
    val all = rememberGroceries()
    val seats = basket.seats
    val (top, low) = remember(all, seats) { (all ?: Groceries()).rows(seats) }
    val end = remember { BringIntoViewRequester() }
    var size by remember { mutableStateOf(IntSize.Zero) }
    val last = with(LocalDensity.current) { ROW.toPx() }
    val adds = basket.adds
    val before = remember { adds }
    LaunchedEffect(basket.taps) {
        delay(STAY_MS)
        basket.rest()
    }
    LaunchedEffect(adds) {
        if (adds == before) return@LaunchedEffect
        delay(GROW_MS)
        end.bringIntoView(Rect(0f, size.height - last, size.width.toFloat(), size.height.toFloat()))
    }
    DisposableEffect(basket) { onDispose { basket.rest() } }
    val row = { r: Ticked ->
        Entry(r.item.name, key = r.item.id, on = r.on, many = true, ink = if (r.on) Tint.sub else Tint.text, trail = { IconButton(Glyph.CLOSE, S.Shop.remove(r.item.name), tint = Tint.sub) { basket.mark(Fate.REMOVE, r.item) } }) {
            basket.mark(if (r.on) Fate.UNBOUGHT else Fate.BOUGHT, r.item)
        }
    }
    val often: @Composable () -> Unit = {
        val names = (seats ?: all)?.often.orEmpty()
        if (names.isNotEmpty()) Box(Modifier.padding(horizontal = 4.dp)) {
            Headed(S.Shop.often) {
                Flow { for (one in names) key(one.name) { Chip(one.name, enabled = one in all?.often.orEmpty(), glyph = Glyph.PLUS) { basket.again(one.name) } } }
            }
        }
    }
    RoomPage(
        S.groceries, onBack, foot = { GroceryComposer(all != null) },
        first = { wide ->
            if (all == null) Waits() else {
                if (!wide) often()
                if (top.isEmpty() && low.isEmpty()) Alone(Doing.RESTING, S.Shop.empty)
                Entries(top.map(row), Modifier.bringIntoViewRequester(end).onSizeChanged { size = it }, title = S.Shop.buy)
                if (low.isNotEmpty()) {
                    Entries(low.map(row), title = S.Shop.bought)
                    BigButton(S.Shop.clear, Modifier.fillMaxWidth(), enabled = all.got.isNotEmpty(), quiet = true) { basket.clear() }
                }
            }
        },
        second = { wide ->
            if (all != null) {
                if (wide) often()
                Entries((seats ?: all).home.map { item ->
                    val here = item in all.home
                    Entry(item.name, key = item.id, under = {
                        Flow {
                            Chip(S.Shop.used, enabled = here) { basket.mark(Fate.USED, item) }
                            Chip(S.Shop.tossed, enabled = here) { basket.mark(Fate.TOSSED, item) }
                        }
                    })
                }, title = S.Shop.home)
            }
        },
    )
}

@Composable
private fun GroceryComposer(ready: Boolean) {
    val diablo = LocalDiablo.current
    val basket = diablo.basket
    val mike = rememberMike(basket, { basket.trouble(S.Voice.mic) }) {
        diablo.ear.open(basket) { heard ->
            if (heard.text.isNotEmpty()) basket.words = spokenGroceries(basket.words, heard.text) else if (!heard.why.isNullOrEmpty()) basket.trouble(heard.why)
        }
    }
    DisposableEffect(basket) { onDispose { diablo.ear.drop(basket) } }
    Composer(
        basket.words, { basket.words = it }, S.Shop.placeholder, basket::say, sendLabel = S.Shop.add, ready = ready && groceryNames(basket.words).isNotEmpty(),
        mike = mike, fault = basket.fault, onFault = { basket.trouble(null) },
    )
}

@Composable
fun GroceryTile(onClick: () -> Unit) {
    val all = rememberGroceries() ?: return
    Tile(Glyph.CART, S.groceries, onClick, trailing = { Figure("${all.need.size}", S.Shop.toBuy, size = 20) }) { if (all.need.isNotEmpty()) Say(all.need.take(6).joinToString(", ") { it.name }, Type.sub.quiet, lines = 2) }
}
