const API_URL = import.meta.env.VITE_API_URL ?? '';

export type ApiProduct = {
  id: string;
  name: string;
  sku: string;
  quantity: number | string;
  unit: 'packets' | 'kg' | 'pieces' | 'bottles' | 'litres' | 'boxes';
};


async function serviceFetch(path: string, init: RequestInit = {}): Promise<Response> {
  try { return await fetch(`${API_URL}${path}`, init); }
  catch (error) {
    if (init.signal?.aborted) throw error;
    throw new Error('The inventory service is unreachable. Start Invento with npm run dev, then retry.');
  }
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = await response.json();
    const detail = body.detail;
    if (typeof detail === 'string') return detail;
    if (detail?.message === 'Insufficient stock') {
      return `Cannot complete this update. Only ${detail.available} units are available.`;
    }
    return detail?.message ?? `Request failed (${response.status}).`;
  } catch {
    return `Request failed (${response.status}).`;
  }
}

export async function fetchProducts(): Promise<ApiProduct[]> {
  const response = await serviceFetch('/api/v1/products');
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.json();
}

export type Interpretation =
  | { kind: 'confirmation'; operations: Array<{ productId: string; action: 'increase' | 'decrease'; quantity: number }> }
  | { kind: 'answer'; message: string; product: ApiProduct }
  | { kind: 'clarification'; message: string; choices?: ApiProduct[] };

export async function interpretTranscript(transcript: string, mode: 'update' | 'question', signal?: AbortSignal): Promise<Interpretation> {
  const response = await serviceFetch('/api/v1/interpret', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ transcript, mode }), signal,
  });
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.json();
}

export async function serverTranscriptionAvailable(): Promise<boolean> {
  const response = await serviceFetch('/api/v1/voice/capabilities');
  return response.ok && (await response.json()).server_transcription === true;
}

export async function transcribeClip(clip: Blob, signal: AbortSignal): Promise<string> {
  const response = await serviceFetch('/api/v1/voice/transcribe', {
    method: 'POST', headers: { 'Content-Type': clip.type }, body: clip, signal,
  });
  if (!response.ok) throw new Error(await errorMessage(response));
  return (await response.json()).transcript;
}

export class RejectedUpdate extends Error {}

export async function confirmInventory(requestId: string, operations: Array<{ productId: string; action: 'increase' | 'decrease'; quantity: number }>): Promise<{
  movements: Array<{ product_id: string; new_quantity: string | number }>;
}> {
  const response = await serviceFetch('/api/v1/inventory/confirm', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      request_id: requestId,
      operations: operations.map(({ productId, action, quantity }) => ({ product_id: productId, action, quantity })),
    }),
  });
  if (!response.ok) {
    const message = await errorMessage(response);
    if ([400, 401, 403, 404, 409, 422].includes(response.status)) throw new RejectedUpdate(message);
    throw new Error(message);
  }
  return response.json();
}

export async function speakWithGemini(text: string): Promise<void> {
  const response = await serviceFetch('/api/v1/tts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  });
  if (!response.ok) throw new Error(await errorMessage(response));
  const audioUrl = URL.createObjectURL(await response.blob());
  const audio = new Audio(audioUrl);
  const release = () => URL.revokeObjectURL(audioUrl);
  audio.addEventListener('ended', release, { once: true });
  audio.addEventListener('error', release, { once: true });
  try { await audio.play(); }
  catch (error) { release(); throw error; }
}
