type SpeechResult = { isFinal: boolean; 0: { transcript: string } };
export interface Recognizer {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: { results: ArrayLike<SpeechResult> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

declare global {
  interface Window {
    SpeechRecognition?: new () => Recognizer;
    webkitSpeechRecognition?: new () => Recognizer;
  }
}

export function listen(active: Recognizer, signal: AbortSignal, onWords: (text: string) => void,
                       onFinal: (text: string) => void, onError: (message: string) => void) {
  let words = '';
  let final = false;
  const cleanup = () => {
    active.onresult = active.onerror = active.onend = null;
    signal.removeEventListener('abort', cancel);
  };
  const cancel = () => { cleanup(); active.abort(); };
  signal.addEventListener('abort', cancel, { once: true });
  active.lang = 'en-IN';
  active.interimResults = true;
  active.continuous = false;
  active.onresult = ({ results }) => {
    const parts = Array.from(results);
    words = parts.map(part => part[0].transcript.trim()).join(' ').trim();
    final = Boolean(words) && parts.every(part => part.isFinal);
    onWords(words);
  };
  active.onend = () => {
    cleanup();
    if (final) onFinal(words);
    else onError(words ? 'Check the partial transcript before continuing.' : 'No speech was recognized. Try again or type your words.');
  };
  active.onerror = ({ error }) => {
    cleanup();
    const messages: Record<string, string> = {
      'not-allowed': 'Allow microphone access in your browser, or use keyboard dictation.',
      'audio-capture': 'No microphone is available. Check the input device or use keyboard dictation.',
      'network': 'The browser speech service could not connect. Try again or use keyboard dictation.',
    };
    onError(messages[error] ?? 'Speech was unclear. Try again or edit the transcript.');
  };
  try { active.start(); }
  catch { cleanup(); onError('The microphone could not start. Check its permission or use keyboard dictation.'); }
  return () => active.stop();
}

export function recordingFormat(): string | undefined {
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') return;
  return ['audio/webm', 'audio/ogg', 'audio/mp4'].find(type => MediaRecorder.isTypeSupported(type));
}

export async function recordClip(mimeType: string, signal: AbortSignal,
                                 onReady: (stop: () => void) => void): Promise<Blob> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  try {
    signal.throwIfAborted();
    const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 64000 });
    const chunks: BlobPart[] = [];
    return await new Promise<Blob>((resolve, reject) => {
      const stop = () => { if (recorder.state === 'recording') recorder.stop(); };
      const timer = window.setTimeout(stop, 60000);
      const cancel = () => { stop(); reject(new DOMException('Cancelled', 'AbortError')); };
      const cleanup = () => { clearTimeout(timer); signal.removeEventListener('abort', cancel); };
      signal.addEventListener('abort', cancel, { once: true });
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onstop = () => { cleanup(); resolve(new Blob(chunks, { type: mimeType })); };
      recorder.onerror = () => { cleanup(); reject(new Error('Recording failed. Try recording again.')); };
      try { recorder.start(); onReady(stop); }
      catch (error) { cleanup(); reject(error); }
    });
  } finally {
    stream.getTracks().forEach(track => track.stop());
  }
}
