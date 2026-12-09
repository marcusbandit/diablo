import { useState } from "react";
import { ActivityIndicator, Image, Pressable, Text, View } from "react-native";

import type { Tile } from "../drafts";
import type { Attached } from "../engine/wire";
import { S } from "../strings";
import { color, font, radius, space, type } from "../tokens";
import { Cross } from "./Icon";
import { useStored } from "./Stored";
import { Viewer } from "./Viewer";

const TILE = 72;

function size(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

const isPicture = (f: Attached) => ["image/jpeg", "image/png", "image/webp", "image/gif"].includes(f.media_type);

function Photo({ f, wide, still }: { f: Attached; wide: boolean; still: boolean }) {
  const { source, onLoad } = useStored(f.id);
  const [full, setFull] = useState(false);
  return (
    <>
    <Pressable
      onPress={() => setFull(true)}
      disabled={!source || still}
      accessibilityRole={still ? undefined : "imagebutton"}
      accessibilityLabel={f.name}
      style={{ width: wide ? 220 : 108, height: wide ? 165 : 108, borderRadius: radius.field, overflow: "hidden", backgroundColor: color.his }}
    >
      {source ? <Image source={source} style={{ width: "100%", height: "100%" }} resizeMode="cover" resizeMethod="resize" onLoad={onLoad} accessibilityLabel={f.name} /> : null}
    </Pressable>
    {full && source ? <Viewer source={source} label={f.name} onClose={() => setFull(false)} /> : null}
    </>
  );
}

/** The files that went with a line of his, in its bubble. */
export function Sent({ files, ink, still = false }: { files: Attached[]; ink: string; still?: boolean }) {
  const photos = files.filter(isPicture);
  const rest = files.filter((f) => !isPicture(f));
  return (
    <View style={{ gap: space(1.5) }}>
      {photos.length ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(1), maxWidth: 220 }}>
          {photos.map((f) => (
            <Photo key={f.id} f={f} wide={photos.length === 1} still={still} />
          ))}
        </View>
      ) : null}
      {rest.map((f) => (
        <View key={f.id} style={{ flexDirection: "row", alignItems: "baseline", gap: space(2) }}>
          <Text numberOfLines={1} ellipsizeMode="middle" style={{ flexShrink: 1, color: ink, fontFamily: font.heavy, ...type.body }}>
            {f.name}
          </Text>
          <Text style={{ color: ink, fontFamily: font.medium, ...type.sub }}>{size(f.size)}</Text>
        </View>
      ))}
    </View>
  );
}

/** A photo or file picked for the message being written, with a cross to take it out again. */
export function Attaching({ t, onRemove, onAgain }: { t: Tile; onRemove: () => void; onAgain: () => void }) {
  const refused = t.state === "big" ? S.attach.tooBig : t.state === "empty" ? S.attach.empty : null;
  const wrong = t.state === "failed" || refused !== null;
  const picture = !!t.uri && !refused;
  const [full, setFull] = useState(false);
  return (
    <View style={{ paddingTop: space(1.5), paddingRight: space(1.5) }}>
      <Pressable
        onPress={t.state === "failed" ? onAgain : () => setFull(true)}
        disabled={t.state !== "failed" && !picture}
        accessibilityRole={t.state === "failed" ? "button" : picture ? "imagebutton" : undefined}
        accessibilityLabel={t.state === "failed" ? `${t.name}. ${S.attach.again}` : t.name}
        style={{ height: TILE, width: t.uri && !refused ? TILE : 148, borderRadius: radius.field, overflow: "hidden", backgroundColor: color.his, borderWidth: wrong ? 2 : 0, borderColor: color.attention, justifyContent: "center" }}
      >
        {picture && t.uri ? (
          <Image source={{ uri: t.uri }} style={{ width: "100%", height: "100%", opacity: t.state === "ready" ? 1 : 0.45 }} resizeMode="cover" />
        ) : (
          <View style={{ paddingHorizontal: space(3), gap: space(0.5) }}>
            <Text numberOfLines={2} ellipsizeMode="middle" style={{ color: color.text, fontFamily: font.heavy, ...type.sub }}>
              {t.name}
            </Text>
            <Text style={{ color: wrong ? color.text : color.sub, fontFamily: font.medium, ...type.small }}>{refused ?? size(t.size)}</Text>
          </View>
        )}
        {t.state === "sending" ? <ActivityIndicator color={color.text} style={{ position: "absolute", alignSelf: "center" }} /> : null}
        {t.state === "failed" ? (
          <View style={{ position: "absolute", alignSelf: "center", width: 24, height: 24, borderRadius: 12, backgroundColor: color.attention, alignItems: "center" }}>
            <Text style={{ color: color.attentionInk, fontFamily: font.heavy, fontSize: 15, lineHeight: 23 }}>!</Text>
          </View>
        ) : null}
      </Pressable>
      <Pressable
        onPress={onRemove}
        accessibilityRole="button"
        accessibilityLabel={S.attach.remove(t.name)}
        hitSlop={space(2)}
        style={{ position: "absolute", top: 0, right: 0, width: 24, height: 24, borderRadius: 12, backgroundColor: color.mine, alignItems: "center", justifyContent: "center" }}
      >
        <Cross ink={color.mineInk} />
      </Pressable>
      {full && t.uri ? <Viewer source={{ uri: t.uri }} label={t.name} onClose={() => setFull(false)} /> : null}
    </View>
  );
}
