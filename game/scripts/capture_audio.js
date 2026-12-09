// Test/recording instrumentation: tee actual WebAudio output into MediaRecorder.
// It does not create sounds, alter game state, or replace the audible output.
(() => {
  const OriginalContext = window.AudioContext || window.webkitAudioContext;
  if (!OriginalContext || !window.MediaRecorder) return;
  const captures = [];
  const byContext = new WeakMap();
  const connected = new WeakSet();
  const originalConnect = AudioNode.prototype.connect;
  AudioNode.prototype.connect = function (destination, ...args) {
    const capture = byContext.get(this.context);
    if (capture && destination === this.context.destination && !connected.has(this)) {
      connected.add(this);
      originalConnect.call(this, capture.destination);
    }
    return originalConnect.call(this, destination, ...args);
  };
  const RecorderContext = new Proxy(OriginalContext, {
    construct(Target, args) {
      const context = Reflect.construct(Target, args);
      const destination = context.createMediaStreamDestination();
      // Keep silent intervals in the recording timeline when the game has no
      // active sound nodes. This source is exactly zero and is never audible.
      const keepAlive = context.createConstantSource();
      keepAlive.offset.value = 0;
      keepAlive.connect(destination);
      keepAlive.start();
      const options = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? {mimeType: 'audio/webm;codecs=opus', audioBitsPerSecond: 128000} : {};
      const recorder = new MediaRecorder(destination.stream, options);
      const capture = {context, destination, keepAlive, recorder, chunks: [], startedAt: performance.now() / 1000};
      byContext.set(context, capture);
      recorder.ondataavailable = event => {
        if (event.data.size) capture.chunks.push(event.data);
      };
      recorder.start(500);
      captures.push(capture);
      return context;
    }
  });
  window.AudioContext = RecorderContext;
  if (window.webkitAudioContext) window.webkitAudioContext = RecorderContext;
  window.__finishActualAudioCapture = async () => {
    const result = [];
    for (const capture of captures) {
      if (capture.recorder.state !== 'inactive') {
        await new Promise(resolve => {
          capture.recorder.onstop = resolve;
          capture.recorder.stop();
        });
      }
      const blob = new Blob(capture.chunks, {type: capture.recorder.mimeType});
      capture.keepAlive.stop();
      const base64 = await new Promise(resolve => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(',')[1]);
        reader.readAsDataURL(blob);
      });
      result.push({startedAt: capture.startedAt, mimeType: capture.recorder.mimeType,
                   bytes: blob.size, sampleRate: capture.context.sampleRate, base64});
    }
    return result;
  };
  localStorage.setItem('abyss_muted', 'false');
})();
