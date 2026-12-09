/** A fetch whose body can be read as it arrives: the browser's own. */
export const streamFetch = (input: string, init?: RequestInit): Promise<Response> => globalThis.fetch(input, init);
