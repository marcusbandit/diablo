import { AppRegistry, Platform } from "react-native";
import { requireOptionalNativeModule } from "expo";

type Native = { later(waiting: boolean): void; delivered(all: boolean): void };

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("DiabloOutbox") : null;

/** Sends what waits while the app is closed (modules/diablo-outbox). A no-op off Android. */
export const outbox = {
  /** Asks Android to start the app's sending once there is a connection, or calls that off. */
  later: (waiting: boolean) => native?.later(waiting),
  /** What Android runs then. `deliver` answers whether everything went. */
  onStart: (deliver: () => Promise<boolean>) => {
    if (!native) return;
    AppRegistry.registerHeadlessTask("DiabloOutbox", () => async () => native.delivered(await deliver().catch(() => false)));
  },
};
