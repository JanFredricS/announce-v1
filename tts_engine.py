"""
tts_engine.py — Chatterbox Multilingual TTS wrapper
Handles model loading, voice cloning, and audio generation.
"""

import os
import threading
import hashlib
import json
from pathlib import Path
import numpy as np
from typing import Optional, Callable

# Audio output
import sounddevice as sd
import soundfile as sf

import config_manager as cfg_mgr


# ─── Model singleton ──────────────────────────────────────────────────────────

_model = None
_model_lock = threading.Lock()
_model_loading = False

_REQUIRED_MODEL_FILES = {
    "ve.pt",
    "t3_mtl23ls_v2.safetensors",
    "s3gen.pt",
    "grapheme_mtl_merged_expanded_v1.json",
}


def _normalize_text_for_cache(text: str) -> str:
    """Normalize whitespace so equal phrases map to the same cache entry."""
    return " ".join(text.split()).strip()


def _voice_signature(voice_path: Optional[str]) -> Optional[dict]:
    """Return a signature that changes when the voice reference file changes."""
    if not voice_path:
        return None
    if not os.path.isfile(voice_path):
        return {"path": os.path.abspath(voice_path), "missing": True}
    stat = os.stat(voice_path)
    return {
        "path": os.path.abspath(voice_path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def _cache_path_for_request(
    text: str,
    voice_path: Optional[str],
    language: str,
    exaggeration: float,
    cfg_weight: float,
) -> str:
    payload = {
        "text": _normalize_text_for_cache(text),
        "voice": _voice_signature(voice_path),
        "language": language,
        "exaggeration": round(float(exaggeration), 6),
        "cfg_weight": round(float(cfg_weight), 6),
    }
    key_src = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(key_src.encode("utf-8")).hexdigest()
    return str(cfg_mgr.CACHE_DIR / f"{digest}.wav")


def _log(msg: str):
    """Simple timestamped logger."""
    import datetime
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def _find_local_model_dir() -> Optional[Path]:
    """Return a local checkpoint dir if configured and complete."""
    cfg = cfg_mgr.load()
    candidates = [
        cfg.get("model_dir"),
        os.getenv("CHATTERBOX_MODEL_DIR"),
        cfg_mgr.BASE_DIR / "models" / "chatterbox",
    ]

    seen = set()
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).expanduser()
        try:
            path = path.resolve()
        except OSError:
            path = path.absolute()

        if path in seen or not path.is_dir():
            continue
        seen.add(path)

        missing = sorted(name for name in _REQUIRED_MODEL_FILES if not (path / name).is_file())
        if missing:
            _log(f"Ignoring local model dir {path} (missing: {', '.join(missing)})")
            continue

        return path

    return None


def _build_generation_kwargs(
    model,
    text: str,
    language: str,
    exaggeration: float,
    cfg_weight: float,
    voice_path: Optional[str],
) -> dict:
    """Build validated kwargs for model.generate()."""
    kwargs = {
        "text": text,
        "exaggeration": exaggeration,
        "cfg_weight": cfg_weight,
    }

    if language:
        kwargs["language_id"] = language

    valid_voice_prompt = bool(voice_path and os.path.isfile(voice_path))
    if valid_voice_prompt:
        kwargs["audio_prompt_path"] = voice_path
        _log(f"Using voice clone: {voice_path}")
        return kwargs

    # Chatterbox multilingual requires either prepared conditionals or an audio prompt path.
    if getattr(model, "conds", None) is None:
        raise RuntimeError(
            "Ingen standardstemme er tilgjengelig i modellen. "
            "Velg en aktiv stemme i Admin -> Stemmer, eller legg til conds.pt i lokal modellmappe."
        )

    return kwargs


def _ensure_perth_watermarker_available() -> None:
    """Ensure Chatterbox can construct a watermarker on constrained environments."""
    try:
        import perth
    except Exception as exc:
        _log(f"Perth import warning: {exc}")
        return

    wm_cls = getattr(perth, "PerthImplicitWatermarker", None)
    if callable(wm_cls):
        return

    dummy_cls = getattr(perth, "DummyWatermarker", None)
    if callable(dummy_cls):
        perth.PerthImplicitWatermarker = dummy_cls
        _log("Perth implicit watermarker unavailable; using dummy watermarker fallback.")


def _enable_local_cangjie_override(local_model_dir: Path) -> None:
    """Prefer local Cangjie mapping file to avoid network calls on locked-down PCs."""
    cangjie_path = local_model_dir / "Cangjie5_TC.json"
    if not cangjie_path.is_file():
        return

    try:
        import huggingface_hub
    except Exception as exc:
        _log(f"huggingface_hub import warning: {exc}")
        return

    original = huggingface_hub.hf_hub_download

    def _local_first_hf_hub_download(*args, **kwargs):
        filename = kwargs.get("filename")
        if filename is None and len(args) >= 2:
            filename = args[1]
        if filename == "Cangjie5_TC.json":
            return str(cangjie_path)
        return original(*args, **kwargs)

    huggingface_hub.hf_hub_download = _local_first_hf_hub_download
    _log(f"Using local Cangjie mapping: {cangjie_path}")


def get_model():
    """Lazy-load the Chatterbox Multilingual model (once, thread-safe)."""
    global _model, _model_loading
    with _model_lock:
        if _model is None:
            _model_loading = True
            try:
                _log("Importing torch...")
                import torch
                _log(f"Torch version: {torch.__version__}")

                _ensure_perth_watermarker_available()

                local_model_dir = _find_local_model_dir()
                if local_model_dir:
                    _enable_local_cangjie_override(local_model_dir)

                # MPS (Apple Silicon) can hang with some diffusers versions — use cpu
                device = torch.device("cpu")
                _log(f"Using device: {device}")

                _log("Importing ChatterboxMultilingualTTS...")
                from chatterbox.mtl_tts import ChatterboxMultilingualTTS

                if local_model_dir:
                    _log(f"Loading model from local directory: {local_model_dir}")
                    _model = ChatterboxMultilingualTTS.from_local(local_model_dir, device=str(device))
                else:
                    _log("Calling from_pretrained() — this may take 20–60s first time...")
                    _model = ChatterboxMultilingualTTS.from_pretrained(device=device)
                _log(f"Model loaded OK. Sample rate: {_model.sr}")

            except ImportError:
                raise RuntimeError(
                    "chatterbox-tts not installed.\n"
                    "Run: pip install chatterbox-tts"
                )
            except Exception as exc:
                if "huggingface" in str(exc).lower() or "hf_hub" in str(exc).lower():
                    raise RuntimeError(
                        "Model download failed. This app uses Hugging Face by default on first run.\n\n"
                        "Alternative: copy the Chatterbox model files into models/chatterbox/ or set CHATTERBOX_MODEL_DIR / config.model_dir.\n"
                        "Required files: ve.pt, t3_mtl23ls_v2.safetensors, s3gen.pt, grapheme_mtl_merged_expanded_v1.json"
                    ) from exc
                if "NoneType" in str(exc) and "callable" in str(exc):
                    raise RuntimeError(
                        "Model initialization failed in the watermark module.\n"
                        "Try reinstalling dependencies: pip install --upgrade chatterbox-tts resemble-perth"
                    ) from exc
                raise
            finally:
                _model_loading = False
        return _model


# ─── Device helpers ───────────────────────────────────────────────────────────

def list_output_devices() -> list[dict]:
    """Return all audio output devices with index and name."""
    devices = sd.query_devices()
    out = []
    for i, d in enumerate(devices):
        if d["max_output_channels"] > 0:
            out.append({"index": i, "name": d["name"]})
    return out


def find_device_index(name: str) -> Optional[int]:
    """Find device index by partial name match (case-insensitive)."""
    if name is None:
        return None
    name_lower = name.lower()
    for d in list_output_devices():
        if name_lower in d["name"].lower():
            return d["index"]
    return None


# ─── Audio playback ───────────────────────────────────────────────────────────

def play_audio(
    wav: np.ndarray,
    sample_rate: int,
    device_index: Optional[int],
    blocking: bool = False,
):
    """Play numpy audio array to a specific device (never the system default)."""
    if wav.dtype != np.float32:
        wav = wav.astype(np.float32)
    peak = np.max(np.abs(wav))
    if peak > 1.0:
        wav = wav / peak

    sd.play(wav, samplerate=sample_rate, device=device_index, blocking=blocking)
    if blocking:
        sd.wait()


def stop_audio():
    sd.stop()


# ─── TTS generation ───────────────────────────────────────────────────────────

def generate_and_play(
    text: str,
    voice_path: Optional[str],
    device_index: Optional[int],
    language: str = "no",
    exaggeration: float = 0.5,
    cfg_weight: float = 3.0,
    on_start: Optional[Callable] = None,
    on_done: Optional[Callable] = None,
    on_error: Optional[Callable] = None,
):
    """
    Generate TTS in a background thread and play to the specified device.
    Callbacks are called on the thread (use after() for Tkinter).
    """
    def _worker():
        try:
            if on_start:
                on_start()

            cache_path = _cache_path_for_request(
                text=text,
                voice_path=voice_path,
                language=language,
                exaggeration=exaggeration,
                cfg_weight=cfg_weight,
            )

            if os.path.isfile(cache_path):
                _log(f"Cache hit: {os.path.basename(cache_path)}")
                wav_np, sample_rate = sf.read(cache_path, dtype="float32")
            else:
                _log("Getting model...")
                model = get_model()

                kwargs = _build_generation_kwargs(
                    model=model,
                    text=text,
                    language=language,
                    exaggeration=exaggeration,
                    cfg_weight=cfg_weight,
                    voice_path=voice_path,
                )

                _log(f"Generating speech: '{text[:60]}...' lang={language}")
                wav_tensor = model.generate(**kwargs)

                try:
                    wav_np = wav_tensor.squeeze().cpu().numpy()
                except AttributeError:
                    wav_np = np.array(wav_tensor).squeeze()

                sample_rate = getattr(model, "sr", 24000)

                try:
                    cfg_mgr.CACHE_DIR.mkdir(exist_ok=True)
                    save_wav(wav_np, sample_rate, cache_path)
                    _log(f"Cache saved: {os.path.basename(cache_path)}")
                except Exception as cache_err:
                    _log(f"Cache save warning: {cache_err}")

            _log("Playing audio...")
            play_audio(wav_np, sample_rate, device_index, blocking=True)
            _log("Playback complete.")

            if on_done:
                on_done()

        except Exception as e:
            _log(f"ERROR: {e}")
            import traceback
            traceback.print_exc()
            if on_error:
                on_error(str(e))

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


def pregenerate_wav(
    text: str,
    voice_path: Optional[str],
    language: str = "no",
    exaggeration: float = 0.5,
    cfg_weight: float = 3.0,
) -> tuple[np.ndarray, int]:
    """Generate and return (wav_array, sample_rate) synchronously."""
    model = get_model()
    kwargs = _build_generation_kwargs(
        model=model,
        text=text,
        language=language,
        exaggeration=exaggeration,
        cfg_weight=cfg_weight,
        voice_path=voice_path,
    )

    wav_tensor = model.generate(**kwargs)
    try:
        wav_np = wav_tensor.squeeze().cpu().numpy()
    except AttributeError:
        wav_np = np.array(wav_tensor).squeeze()

    return wav_np, getattr(model, "sr", 24000)


def save_wav(wav: np.ndarray, sample_rate: int, path: str):
    """Save numpy audio to .wav file."""
    sf.write(path, wav, sample_rate)