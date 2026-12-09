import { Platform, Text, View } from "react-native";

import { openInGmail } from "../gmail";
import { drawsMail, parseMail } from "../mail";
import { S } from "../strings";
import { color, font, radius, space, tone, type } from "../tokens";
import { Chip } from "./Ask";
import { GmailLogo } from "./GmailLogo";

const small = { color: color.sub, fontFamily: font.medium, ...type.small } as const;
const MONO = Platform.select({ android: "monospace", ios: "Menlo", default: "ui-monospace, monospace" });

function Tag({ label, ink }: { label: string; ink: string }) {
  return (
    <View style={{ backgroundColor: ink, borderRadius: radius.control, paddingHorizontal: space(2.5), paddingVertical: space(1) }}>
      <Text style={{ color: tone.ink, fontFamily: font.heavy, ...type.small }}>{label}</Text>
    </View>
  );
}

/** A mail he was told about: who sent it, what it wants, its deadline and whether it is still unread, and a way into Gmail. */
export function MailCard({ b }: { b: Record<string, unknown> }) {
  const m = parseMail(b);
  if (!drawsMail(b)) return null;
  const dueInk = m.dueState === "past" ? tone.fail : tone.warn;
  const subject = m.subject && m.subject !== m.summary ? m.subject : "";
  return (
    <View style={{ maxWidth: 560, width: "100%", backgroundColor: color.bg, borderRadius: radius.field + 4, padding: space(4), gap: space(2.5) }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space(2) }}>
        <Text numberOfLines={1} style={{ ...small, color: color.dim, flex: 1, minWidth: 0 }}>{m.account}</Text>
        {m.unread ? <Tag label={S.mail.unread} ink={tone.warn} /> : null}
      </View>
      <View style={{ gap: space(1) }}>
        <Text style={{ color: color.text, fontFamily: font.heavy, ...type.body }}>{m.from}</Text>
        {subject ? <Text style={{ color: color.sub, fontFamily: font.medium, ...type.sub }}>{subject}</Text> : null}
      </View>
      {m.summary ? <Text style={{ color: color.text, fontFamily: font.regular, ...type.body }}>{m.summary}</Text> : null}
      {m.code ? <Text selectable style={{ color: color.text, fontFamily: MONO, fontSize: 28, lineHeight: 34, letterSpacing: 4 }}>{m.code}</Text> : null}
      {m.dueWords || m.note ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space(2) }}>
          {m.dueWords ? <Tag label={m.dueState === "past" ? S.mail.pastDue(m.dueWords) : S.mail.due(m.dueWords)} ink={dueInk} /> : null}
          {m.note ? <Tag label={m.note} ink={color.sub} /> : null}
        </View>
      ) : null}
      {m.url ? (
        <View style={{ flexDirection: "row", marginTop: space(1) }}>
          <Chip label={S.mail.open} icon={<GmailLogo height={type.sub.lineHeight - 3} />} onBubble onPress={() => openInGmail(m.url)} />
        </View>
      ) : null}
    </View>
  );
}
