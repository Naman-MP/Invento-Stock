import io
import wave

from fastapi import HTTPException, status
from google import genai
from google.genai import types

from .config import get_settings


def synthesize_speech(text: str, voice: str | None = None, language_code: str | None = None) -> tuple[bytes, str]:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Gemini TTS is not configured. Set GEMINI_API_KEY.")

    client = genai.Client(api_key=settings.gemini_api_key, http_options=types.HttpOptions(timeout=15_000))
    try:
        response = client.models.generate_content(
            model=settings.gemini_tts_model,
            contents=text,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    language_code=language_code,
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice or settings.gemini_tts_voice)
                    ),
                ),
            ),
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Gemini TTS request failed: {type(exc).__name__}") from exc

    parts = getattr(response, "parts", None)
    if parts is None and response.candidates:
        content = response.candidates[0].content
        parts = content.parts if content else []
    for part in parts or []:
        if part.inline_data and part.inline_data.data:
            audio = part.inline_data.data
            mime_type = (part.inline_data.mime_type or "audio/l16").lower()
            # Gemini 2.5 returns headerless 24 kHz mono 16-bit PCM. Browsers need a WAV container.
            if "l16" in mime_type or "pcm" in mime_type:
                if len(audio) % 2:
                    raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Gemini returned invalid audio data")
                output = io.BytesIO()
                with wave.open(output, "wb") as wav:
                    wav.setnchannels(1)
                    wav.setsampwidth(2)
                    wav.setframerate(24_000)
                    wav.writeframes(audio)
                return output.getvalue(), "audio/wav"
            return audio, mime_type
    raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Gemini returned no audio data")
