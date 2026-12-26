import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../services/api';

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
  isFinal: boolean;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: SpeechRecognitionEventLike) => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function cleanForSpeech(text: string): string {
  return text
    .replace(/\|/g, ' ')
    .replace(/[-]{3,}/g, ' ')
    .replace(/[*_`#]+/g, '')
    .replace(/\s+/g, ' ')
    .replace(/₹\s*(\d+)/g, '$1 rupees')
    .trim();
}

export function useVoiceChat(options: {
  onTranscript: (text: string, autoSubmit: boolean) => void;
  onError: (msg: string) => void;
}) {
  const { onTranscript, onError } = options;
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [autoSpeak, setAutoSpeak] = useState(false);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const finalTranscriptRef = useRef('');

  const stopSpeaking = useCallback(() => {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setSpeakingId(null);
  }, []);

  const speak = useCallback(
    (text: string, messageId: string) => {
      if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
        onError('Text-to-speech is not supported in this browser.');
        return;
      }
      const cleaned = cleanForSpeech(text);
      if (!cleaned) return;
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(cleaned);
      utter.lang = 'en-IN';
      utter.rate = 1.02;
      utter.onend = () => setSpeakingId(null);
      utter.onerror = () => setSpeakingId(null);
      setSpeakingId(messageId);
      window.speechSynthesis.speak(utter);
    },
    [onError],
  );

  const stopListening = useCallback(() => {
    if (recognitionRef.current) {
      recognitionRef.current.stop();
      recognitionRef.current = null;
    }
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      recorderRef.current.stop();
    }
    setListening(false);
  }, []);

  const startListening = useCallback(async () => {
    stopSpeaking();
    finalTranscriptRef.current = '';

    // Prefer MediaRecorder + Groq Whisper if available, else Web Speech API
    const w = window as unknown as {
      SpeechRecognition?: SpeechRecognitionCtor;
      webkitSpeechRecognition?: SpeechRecognitionCtor;
    };

    if (typeof navigator !== 'undefined' && navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined') {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const recorder = new MediaRecorder(stream);
        chunksRef.current = [];
        recorder.ondataavailable = (evt) => {
          if (evt.data.size > 0) chunksRef.current.push(evt.data);
        };
        recorder.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop());
          recorderRef.current = null;
          setListening(false);
          const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' });
          if (blob.size < 500) return;
          setTranscribing(true);
          try {
            const text = await api.transcribeAudio(blob);
            if (text.trim()) onTranscript(text.trim(), true);
            else onError('No speech detected. Please try again.');
          } catch (err) {
            onError(err instanceof Error ? err.message : 'Voice transcription failed.');
          } finally {
            setTranscribing(false);
          }
        };
        recorderRef.current = recorder;
        recorder.start();
        setListening(true);
        return;
      } catch {
        // Fall through to browser SpeechRecognition if MediaRecorder fails
      }
    }

    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Ctor) {
      onError('Microphone access is unavailable in this browser.');
      return;
    }

    const rec = new Ctor();
    rec.lang = 'en-IN';
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = (event) => {
      let combined = '';
      for (let i = 0; i < event.results.length; i++) {
        combined += event.results[i][0].transcript;
      }
      finalTranscriptRef.current = combined.trim();
      onTranscript(finalTranscriptRef.current, false);
    };
    rec.onerror = (event) => {
      setListening(false);
      recognitionRef.current = null;
      if (event.error && event.error !== 'no-speech' && event.error !== 'aborted') {
        onError(`Voice error: ${event.error}`);
      }
    };
    rec.onend = () => {
      setListening(false);
      recognitionRef.current = null;
      if (finalTranscriptRef.current) {
        onTranscript(finalTranscriptRef.current, true);
      }
    };
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  }, [onError, onTranscript, stopSpeaking]);

  const toggleListening = useCallback(() => {
    if (listening) stopListening();
    else void startListening();
  }, [listening, startListening, stopListening]);

  useEffect(() => {
    return () => {
      stopListening();
      stopSpeaking();
    };
  }, [stopListening, stopSpeaking]);

  return {
    listening,
    transcribing,
    speakingId,
    autoSpeak,
    setAutoSpeak,
    toggleListening,
    speak,
    stopSpeaking,
  };
}
