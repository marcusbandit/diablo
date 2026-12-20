import { useEffect, useState } from "react";
import { BackHandler, Platform, Text, TextInput, View } from "react-native";

import { headTime } from "../groups";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { type Figure, parseLeft } from "../usage";
import { Chip } from "./Ask";

export function LeftControl({ figure, name, asOf, onSave }: { figure: Figure; name: string; asOf?: number | null; onSave: (value: number | null) => Promise<string | null> }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || Platform.OS === "web") return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => (setOpen(false), true));
    return () => sub.remove();
  }, [open]);

  const live = asOf ? S.usage.liveAsOf(name, headTime(asOf)) : S.usage.live(name);
  const basis = figure.live ? live : figure.left === null ? "" : figure.since ? S.usage.estimatedSince(headTime(figure.since)) : S.usage.estimated;
  const send = (value: number | null) => {
    setBusy(true);
    setError("");
    void onSave(value).then((why) => {
      setBusy(false);
      setError(why ?? "");
      if (why === null) setOpen(false);
    });
  };
  const save = () => {
    const value = parseLeft(text);
    if (value === null) return setError(S.usage.invalid);
    send(value);
  };
  if (!basis && !figure.editable) return null;

  return (
    <View style={{ gap: space(2.5) }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space(3) }}>
        <Text style={{ flexGrow: 1, flexShrink: 1, color: color.dim, fontFamily: font.regular, ...type.sub }}>{basis}</Text>
        {figure.editable && !open ? (
          <Chip
            label={S.usage.setBalance}
            onPress={() => {
              setText("");
              setError("");
              setOpen(true);
            }}
          />
        ) : null}
      </View>
      {figure.editable && open ? (
        <View style={{ gap: space(2.5) }}>
          <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{S.usage.fieldCharacters}</Text>
          <TextInput
            value={text}
            onChangeText={setText}
            onSubmitEditing={save}
            autoFocus
            keyboardType="number-pad"
            returnKeyType="done"
            accessibilityLabel={S.usage.fieldCharacters}
            style={{ backgroundColor: color.press, borderRadius: radius.field, paddingHorizontal: space(3), paddingVertical: space(2.5), color: color.text, fontFamily: font.medium, ...type.row }}
          />
          {error ? <Text style={{ color: color.attention, fontFamily: font.regular, ...type.sub }}>{error}</Text> : null}
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
            <Chip strong label={S.usage.save} onPress={save} disabled={busy} />
            {figure.set ? <Chip label={S.usage.clearLeft} onPress={() => send(null)} disabled={busy} /> : null}
            <Chip label={S.usage.cancelLeft} onPress={() => setOpen(false)} />
          </View>
        </View>
      ) : null}
    </View>
  );
}
