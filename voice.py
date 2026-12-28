"""Push-to-talk local speech recognition. No audio is sent off-device."""
from __future__ import annotations
import tempfile,threading,wave
from pathlib import Path
from workspace import home_paths
from forge_core import HOME,json_load
class Recorder:
    def __init__(self):
        self.stream=None;self.chunks=[];self.rate=16000;self.lock=threading.Lock();self.error=None
    def start(self):
        if self.stream is not None:raise RuntimeError("Microphone is already recording")
        import sounddevice as sd
        device=sd.query_devices(kind="input");self.rate=int(device["default_samplerate"]);self.chunks=[];self.error=None
        def receive(indata,frames,timing,status):
            if status:self.error=str(status)
            with self.lock:self.chunks.append(bytes(indata))
        self.stream=sd.RawInputStream(samplerate=self.rate,channels=1,dtype="int16",callback=receive)
        try:self.stream.start()
        except BaseException:self.stream.close();self.stream=None;raise
    def stop(self):
        stream=self.stream
        if stream is None:raise RuntimeError("Microphone is not recording")
        self.stream=None
        try:stream.stop()
        finally:stream.close()
        with self.lock:data=b"".join(self.chunks);self.chunks=[]
        if not data:raise RuntimeError("No microphone audio captured")
        return data,self.rate
    def close(self):
        if self.stream is not None:
            try:self.stream.abort()
            finally:self.stream.close();self.stream=None
class Speech:
    def __init__(self):self.model=None;self.lock=threading.Lock()
    def prepare(self):
        from faster_whisper import WhisperModel
        with self.lock:
            if self.model is None:
                cache=Path(home_paths()["models"])/"whisper";cache.mkdir(parents=True,exist_ok=True)
                settings=json_load(HOME/"studio-settings.json",{});selected=settings.get("speech_model") or "base"
                self.model=WhisperModel(selected,device="cpu",compute_type="int8",download_root=str(cache))
    def warmup(self):
        def task():
            try:self.prepare()
            except Exception:pass  # Transcribe reports actual download/load failure to UI.
        threading.Thread(target=task,daemon=True).start()
    def transcribe(self,data,rate):
        self.prepare()
        with self.lock:
            with tempfile.TemporaryDirectory(prefix="afx-speech-") as tmp:
                p=Path(tmp)/"speech.wav"
                with wave.open(str(p),"wb") as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate);w.writeframes(data)
                segments,_=self.model.transcribe(str(p),beam_size=3,vad_filter=True,task="transcribe")
                text=" ".join(s.text.strip() for s in segments if s.text.strip()).strip()
                if not text:raise RuntimeError("No speech detected. Try again closer to the microphone.")
                return text
