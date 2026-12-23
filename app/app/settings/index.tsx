import { router } from "expo-router";
import { useEffect } from "react";
import { View } from "react-native";

import { assist } from "../../modules/diablo-assist";
import { health } from "../../modules/diablo-health";
import { phone } from "../../modules/diablo-phone";
import { S } from "../../src/strings";
import { space } from "../../src/tokens";
import { Group, Line, SettingsPage } from "../../src/ui/SettingsRows";
import { UpdateOffer } from "../../src/ui/Update";
import { engine, useEngine } from "../../src/useEngine";
import { useNow } from "../../src/useNow";
import { useProducts } from "../../src/useProducts";
import { hubLine, useBody, useEars, useFocused } from "../../src/useSettings";
import { useUpdate } from "../../src/useUpdate";
import { versionName } from "../../src/version";

const open = (page: string) => () => router.push(`/settings/${page}`);

/** The categories, everyday first: what he hears and does on the phone, then the hub and the app itself. */
export default function Settings() {
  const s = useEngine(({ claude, hubWatch, link }) => ({ claude, hubWatch, link }));
  const u = useUpdate();
  const ears = useEars();
  const body = useBody();
  const { module } = useProducts();
  const now = useNow(useFocused(), 5000) * 1000;
  const hub = hubLine(s.hubWatch, s.link, !!s.claude?.needed, now);
  useEffect(() => {
    void engine.refreshClaude();
  }, []);
  return (
    <SettingsPage title={S.settings.title}>
      {u.installed && u.release ? (
        <Group>
          <View style={{ paddingHorizontal: space(4), paddingVertical: space(3.5) }}>
            <UpdateOffer u={u} />
          </View>
        </Group>
      ) : null}
      <Group>
        <Line label={S.settings.voice} value={assist.available ? ears.hearing : null} warn={assist.available && ears.trouble} onPress={open("voice")} />
        {phone.available ? <Line label={S.settings.phone} onPress={open("phone")} /> : null}
        {health.available && body ? <Line label={S.health.settings} value={body} onPress={() => router.push("/health")} /> : null}
        {module?.has ? <Line label={S.rooms.meals} onPress={open("meals")} /> : null}
      </Group>
      <Group>
        <Line label={S.settings.hub} value={hub.value} warn={hub.warn} onPress={open("hub")} />
        <Line label={S.settings.app} value={versionName(u.installed)} onPress={open("app")} />
      </Group>
    </SettingsPage>
  );
}
