onrtctransform = ({ transformer: { readable, writable } }) => {
  readable.pipeThrough(new TransformStream({ transform: (frame, out) => { if (frame.type === "key") out.enqueue(frame); } })).pipeTo(writable).catch(() => {});
};
postMessage("ready");
