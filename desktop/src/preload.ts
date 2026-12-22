import { contextBridge, ipcRenderer, type IpcRendererEvent } from "electron";
import { CALLS, CHANGED, type ConnectCalls, type DesktopCalls, type DesktopState } from "./calls.ts";

const call = (name: string) => (value?: unknown) => ipcRenderer.invoke(name, value);

if (location.protocol === "diablo-app:") {
  const connect: ConnectCalls = {
    now: call(CALLS.now) as ConnectCalls["now"],
    find: call(CALLS.find) as ConnectCalls["find"],
    open: call(CALLS.open) as ConnectCalls["open"],
  };
  contextBridge.exposeInMainWorld("diabloConnect", connect);
} else {
  const desktop: DesktopCalls = {
    read: call(CALLS.read) as DesktopCalls["read"],
    change: call(CALLS.change) as DesktopCalls["change"],
    show: call(CALLS.show) as DesktopCalls["show"],
    update: call(CALLS.update) as DesktopCalls["update"],
    leave: call(CALLS.leave) as DesktopCalls["leave"],
    watch: (tell) => {
      const on = (_event: IpcRendererEvent, state: DesktopState) => tell(state);
      ipcRenderer.on(CHANGED, on);
      return () => void ipcRenderer.off(CHANGED, on);
    },
  };
  contextBridge.exposeInMainWorld("diabloDesktop", desktop);
}
