import { fetch as expoFetch } from "expo/fetch";

/** A fetch whose body can be read as it arrives: expo/fetch, since React Native's own cannot. */
export const streamFetch = expoFetch as unknown as (input: string, init?: RequestInit) => Promise<Response>;
