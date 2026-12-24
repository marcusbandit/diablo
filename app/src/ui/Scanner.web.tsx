/** The browser build has no live scanner: there he types the code or picks a photo. */
export const LIVE = false;

export const Scanner = (_: { onCode: (text: string, kind: string) => void }) => null;
