package com.marcusrosado.diablo.app.ui

import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp

@Composable
fun Field(value: String, onChange: (String) -> Unit, label: String, modifier: Modifier = Modifier, lines: Int = 5, example: Boolean = false, number: Boolean = false, unit: String? = null, trailing: (@Composable () -> Unit)? = null) {
    OutlinedTextField(
        value, onChange, modifier.fillMaxWidth().semantics { contentDescription = label },
        label = if (example) null else ({ Text(label) }), placeholder = if (example) ({ Text(label) }) else null, suffix = unit?.let { { Text(it) } }, trailingIcon = trailing,
        singleLine = lines == 1, maxLines = lines, keyboardOptions = keysFor(number),
    )
}

@Composable
fun Cell(value: String, onChange: (String) -> Unit, name: String, modifier: Modifier = Modifier, style: TextStyle = Type.body, hint: String = "", lines: Int = 1, number: Boolean = false, fill: Color = Color.Transparent) {
    val touches = remember { MutableInteractionSource() }
    BasicTextField(
        value, onChange, modifier.semantics { contentDescription = name }, textStyle = style, singleLine = lines == 1, maxLines = lines, keyboardOptions = keysFor(number), interactionSource = touches, cursorBrush = SolidColor(Tint.accent),
        decorationBox = { inner ->
            TextFieldDefaults.DecorationBox(
                value, inner, true, lines == 1, VisualTransformation.None, touches, placeholder = if (hint.isEmpty()) null else ({ Text(hint, style = style.dim, maxLines = 1) }), shape = Shape.field,
                colors = TextFieldDefaults.colors(focusedContainerColor = fill, unfocusedContainerColor = fill, focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent),
                contentPadding = PaddingValues(horizontal = if (fill == Color.Transparent) 0.dp else 12.dp, vertical = 10.dp),
            )
        },
    )
}

private fun keysFor(number: Boolean) = if (number) KeyboardOptions(keyboardType = KeyboardType.Decimal) else KeyboardOptions.Default
