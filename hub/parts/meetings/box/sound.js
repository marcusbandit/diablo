((door, helper) => {
  "use strict";
  const box = globalThis[door];
  if (!box) return;
  delete globalThis[door];
  const RATE = 8000, PIECE = 160, LEAD = 240, EDGE = 32;
  const REMOTE = 0, ELEMENT = 1, PLAYED = 2;
  const { AudioContext, AudioNode, AudioDestinationNode, MediaStream, MediaStreamTrack, MediaStreamTrackProcessor, HTMLMediaElement, RTCPeerConnection, MediaDevices } = globalThis;
  const native = { connect: AudioNode.prototype.connect, disconnect: AudioNode.prototype.disconnect, clone: MediaStreamTrack.prototype.clone };
  const source = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "srcObject");
  const mine = new Set(), taps = new Map(), lines = new Set(), pages = new WeakMap();
  let context = null, mix = null, mouth = null;
  const quietly = (work) => { try { return work(); } catch { return undefined; } };

  const clock = () => {
    context ??= new AudioContext({ sampleRate: RATE, latencyHint: "interactive", sinkId: { type: "none" } });
    if (context.state === "suspended") context.resume().catch(() => {});
    return context;
  };

  const one = (made) => {
    made.channelCount = 1;
    made.channelCountMode = "explicit";
    return made;
  };

  const coded = (samples) => btoa(String.fromCharCode(...new Uint8Array(samples.buffer, samples.byteOffset, samples.byteLength)));

  const hearing = async () => {
    const reader = new MediaStreamTrackProcessor({ track: mix.stream.getAudioTracks()[0], maxBufferSize: 100 }).readable.getReader();
    let piece = new Int16Array(PIECE), at = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      const got = new Float32Array(value.numberOfFrames);
      value.copyTo(got, { planeIndex: 0, format: "f32-planar" });
      value.close();
      if (!taps.size) { at = 0; continue; }
      for (const each of got) {
        piece[at++] = Math.max(-32768, Math.min(32767, Math.round(each * 32768)));
        if (at === PIECE) {
          box("heard", coded(piece));
          piece = new Int16Array(PIECE);
          at = 0;
        }
      }
    }
  };

  const sort = () => {
    for (const [id, tap] of taps) {
      if (tap.track.readyState !== "live" || tap.from?.state === "closed") {
        if (tap.node) quietly(() => native.disconnect.call(tap.node));
        if (tap.holder) source.set.call(tap.holder, null);
        taps.delete(id);
      }
    }
    const best = Math.min(...[...taps.values()].map((tap) => tap.rank));
    for (const tap of taps.values()) {
      if (tap.rank === best && !tap.node) {
        tap.node = clock().createMediaStreamSource(new MediaStream([tap.track]));
        native.connect.call(tap.node, mix);
      } else if (tap.rank !== best && tap.node) {
        native.disconnect.call(tap.node);
        tap.node = null;
      }
    }
  };

  const hear = (track, rank, from = null) => {
    if (track.kind !== "audio" || mine.has(track.id)) return;
    if (!mix) {
      mix = one(clock().createMediaStreamDestination());
      hearing();
      setInterval(sort, 500);
    }
    const known = taps.get(track.id);
    if (known) {
      known.rank = Math.min(known.rank, rank);
    } else {
      const holder = rank === REMOTE ? document.createElement("audio") : null;
      if (holder) {
        holder.muted = true;
        source.set.call(holder, new MediaStream([track]));
        holder.play().catch(() => {});
      }
      taps.set(track.id, { track, rank, from, holder, node: null });
      track.addEventListener("ended", sort);
    }
    sort();
  };

  const prints = (told) => [...String(told?.sdp || "").matchAll(/^a=fingerprint:(.+)$/gm)].map((each) => each[1].trim().toLowerCase());

  const loops = (line, track) => {
    const theirs = prints(line.remoteDescription);
    const far = [...lines].find((each) => each !== line && prints(each.localDescription).some((print) => theirs.includes(print)));
    if (far?.getSenders().some((each) => mine.has(each.track?.id))) mine.add(track.id);
    return Boolean(far);
  };

  let help = null;
  const helped = () => help ??= new Promise((done) => {
    const worker = quietly(() => new Worker(new URL(helper, location.origin)));
    if (!worker) return done(null);
    worker.onmessage = () => done(worker);
    worker.onerror = () => done(null);
  });

  const withhold = async (receiver) => {
    const worker = await helped();
    if (worker && !receiver.transform) quietly(() => { receiver.transform = new RTCRtpScriptTransform(worker); });
  };

  if (RTCPeerConnection) {
    const Line = class extends RTCPeerConnection {
      constructor(settings, ...rest) {
        super(settings, ...rest);
        for (const each of lines) if (each.signalingState === "closed") lines.delete(each);
        lines.add(this);
        this.addEventListener("track", ({ track, receiver }) => {
          if (track.kind === "audio" && !loops(this, track)) hear(track, REMOTE);
          if (track.kind === "video" && helper && !settings?.encodedInsertableStreams) withhold(receiver);
        });
      }
    };
    Object.defineProperty(Line, "name", { value: "RTCPeerConnection" });
    for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection"]) {
      if (name in globalThis) Object.defineProperty(globalThis, name, { value: Line, configurable: true, writable: true });
    }
  }

  Object.defineProperty(HTMLMediaElement.prototype, "srcObject", {
    ...source,
    set(stream) {
      source.set.call(this, stream);
      if (!(stream instanceof MediaStream)) return;
      for (const track of stream.getAudioTracks()) hear(track, ELEMENT);
      stream.addEventListener("addtrack", ({ track }) => { if (source.get.call(this) === stream) hear(track, ELEMENT); });
    },
  });

  const beside = (node) => {
    const own = node.context;
    if (own === context || !(own instanceof AudioContext)) return null;
    if (!pages.has(own)) {
      const made = own.createMediaStreamDestination();
      pages.set(own, made);
      hear(made.stream.getAudioTracks()[0], PLAYED, own);
    }
    return pages.get(own);
  };

  AudioNode.prototype.connect = function connect(to, ...rest) {
    const found = native.connect.call(this, to, ...rest);
    if (to instanceof AudioDestinationNode) quietly(() => native.connect.call(this, beside(this), rest[0] || 0));
    return found;
  };

  AudioNode.prototype.disconnect = function disconnect(...from) {
    native.disconnect.apply(this, from);
    if (from[0] instanceof AudioDestinationNode && pages.has(this.context)) quietly(() => native.disconnect.call(this, pages.get(this.context)));
  };

  const speaking = () => {
    const out = one(clock().createMediaStreamDestination());
    const floor = context.createConstantSource();
    floor.offset.value = 0;
    native.connect.call(floor, out);
    floor.start();
    let next = 0, way = null, tail = null, told = 0;
    const waiting = new Set();

    const fresh = () => {
      way = context.createGain();
      native.connect.call(way, out);
    };

    const put = (samples, at) => {
      const held = context.createBuffer(1, samples.length, RATE);
      held.copyToChannel(samples, 0);
      const node = context.createBufferSource();
      node.buffer = held;
      native.connect.call(node, way);
      node.onended = () => waiting.delete(node);
      waiting.add(node);
      node.start(at / RATE);
      return node;
    };

    const speak = (text) => {
      const raw = Uint8Array.from(atob(text), (each) => each.charCodeAt(0));
      const samples = Float32Array.from(new Int16Array(raw.buffer, 0, raw.length >> 1), (each) => each / 32768);
      if (!samples.length) return;
      const now = Math.ceil(context.currentTime * RATE);
      if (next < now + 16) {
        next = now + LEAD;
        for (let at = 0; at < Math.min(EDGE, samples.length); at++) samples[at] *= at / EDGE;
      } else if (tail) {
        tail.stop();
      }
      put(samples, next);
      next += samples.length;
      const last = samples[samples.length - 1];
      tail = put(Float32Array.from({ length: EDGE }, (_, at) => last * (1 - (at + 1) / EDGE)), next);
    };

    const hush = () => {
      const now = context.currentTime, old = way;
      old.gain.setValueAtTime(1, now);
      old.gain.linearRampToValueAtTime(0, now + 0.01);
      for (const each of waiting) each.stop(now + 0.02);
      setTimeout(() => native.disconnect.call(old), 100);
      next = 0;
      tail = null;
      fresh();
    };

    const left = () => {
      const now = Math.max(0, Math.round((next / RATE - context.currentTime) * 1000));
      if (now || told) box("left", now);
      told = now;
    };

    const follow = async () => {
      for (;;) {
        const got = await box("more", null);
        if (!got) return;
        if (got.hush) hush();
        if (got.sound) speak(got.sound);
        if (got.hush || got.sound) left();
      }
    };

    fresh();
    setInterval(left, 100);
    follow().catch(() => {});
    return out.stream.getAudioTracks()[0];
  };

  const about = { deviceId: "default", groupId: "room", kind: "audioinput", label: "Microphone" };

  const marked = (track) => {
    mine.add(track.id);
    const settings = { deviceId: about.deviceId, groupId: about.groupId, sampleRate: RATE, sampleSize: 16, channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false };
    Object.defineProperties(track, { label: { value: about.label }, getSettings: { value: () => ({ ...settings }) }, applyConstraints: { value: async () => {} } });
    return track;
  };

  MediaStreamTrack.prototype.clone = function clone() {
    const made = native.clone.call(this);
    return mine.has(this.id) ? marked(made) : made;
  };

  const given = async (wanted) => {
    if (!wanted?.audio && !wanted?.video) throw new TypeError("At least one of audio and video must be requested");
    if (wanted.video) throw new DOMException("Requested device not found", "NotFoundError");
    mouth ??= speaking();
    return new MediaStream([marked(native.clone.call(mouth))]);
  };

  if (MediaDevices) {
    MediaDevices.prototype.getUserMedia = function getUserMedia(wanted) { return given(wanted); };
    MediaDevices.prototype.getDisplayMedia = async function getDisplayMedia() { throw new DOMException("Permission denied", "NotAllowedError"); };
    MediaDevices.prototype.enumerateDevices = async function enumerateDevices() {
      const found = Object.create(globalThis.InputDeviceInfo?.prototype || Object.prototype);
      for (const [name, value] of Object.entries({ ...about, toJSON: () => ({ ...about }), getCapabilities: () => ({ deviceId: about.deviceId, groupId: about.groupId }) })) Object.defineProperty(found, name, { value, enumerable: true });
      return [found];
    };
    const older = function getUserMedia(wanted, done, failed) { given(wanted).then(done, failed); };
    for (const name of ["getUserMedia", "webkitGetUserMedia"]) if (name in navigator) Object.defineProperty(navigator, name, { value: older, configurable: true });
  }
})
