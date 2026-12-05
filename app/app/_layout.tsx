import { useFonts } from "expo-font";
import { Stack, usePathname } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import * as SystemUI from "expo-system-ui";
import { useEffect, useState } from "react";
import { View, useWindowDimensions } from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { KeyboardProvider } from "react-native-keyboard-controller";
import Animated, { FadeIn } from "react-native-reanimated";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { MAIN } from "../src/engine/engine";
import { SplitContext, WIDE } from "../src/layout";
import { S } from "../src/strings";
import { color, font, motion } from "../src/tokens";
import { TalkPane } from "../src/ui/TalkPane";
import { useEngineLifecycle } from "../src/useEngine";
import { useUpdateChecks } from "../src/useUpdate";

SplashScreen.preventAutoHideAsync().catch(() => undefined);

/** The rooms, by route: split, Talk on the right talks in the room open on the left. */
const ROOMS: Record<string, { section: string; name: string }> = {
  "/workout": { section: "workout", name: S.rooms.workout },
  "/groceries": { section: "groceries", name: S.rooms.groceries },
  "/reminders": { section: "home", name: S.rooms.reminders },
};

/**
 * Narrow, one page at a time. Wide (unfolded, a book fold, a browser) the screen splits in two
 * equal halves, so the split sits on the hinge: whatever is open on the left, Talk always on the
 * right. The left keeps the same pages either way, so a fold never rebuilds them.
 */
function Shell() {
  const { width: windowWidth } = useWindowDimensions();
  // The shell's own width, not the window's: the window size can lag a fold, the layout never does.
  const [width, setWidth] = useState(windowWidth);
  const split = width >= WIDE;
  const path = usePathname();
  const room = ROOMS[path];
  return (
    <SplitContext.Provider value={split}>
      <View style={{ flex: 1, flexDirection: "row", backgroundColor: color.bg }} onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: color.bg }, animation: "fade" }} />
        </View>
        {split ? (
          <Animated.View entering={FadeIn.duration(motion.glide)} style={{ flex: 1, minWidth: 0, borderLeftWidth: 1, borderLeftColor: color.line }}>
            <TalkPane
              band={path !== "/" && path !== "/talk"}
              section={room?.section ?? MAIN}
              placeholder={room ? S.talkAbout(room.name) : S.talk}
            />
          </Animated.View>
        ) : null}
      </View>
    </SplitContext.Provider>
  );
}

export default function Root() {
  useEngineLifecycle();
  useUpdateChecks();
  const [loaded, failed] = useFonts({
    [font.regular]: require("../assets/fonts/BricolageGrotesque-Regular.ttf"),
    [font.medium]: require("../assets/fonts/BricolageGrotesque-Medium.ttf"),
    [font.heavy]: require("../assets/fonts/BricolageGrotesque-ExtraBold.ttf"),
  });

  useEffect(() => {
    SystemUI.setBackgroundColorAsync(color.bg).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (loaded || failed) SplashScreen.hideAsync().catch(() => undefined);
  }, [loaded, failed]);

  if (!loaded && !failed) return null;
  return (
    <GestureHandlerRootView style={{ flex: 1, backgroundColor: color.bg }}>
      <KeyboardProvider>
        <SafeAreaProvider>
          <StatusBar style="light" />
          <Shell />
        </SafeAreaProvider>
      </KeyboardProvider>
    </GestureHandlerRootView>
  );
}
