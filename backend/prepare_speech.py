"""Download missing model files once, then validate offline loading."""
import subprocess
import sys

from faster_whisper.utils import download_model
from app.agents.local_speech import model_root, whisper_path, piper_path, whisper_model, piper_voice
from app.config import settings

model_root().mkdir(parents=True, exist_ok=True)
if not (whisper_path() / '.ready').exists():
    print(f'Downloading Whisper {settings.local_stt_model} (first run only)...', flush=True)
    download_model(settings.local_stt_model, output_dir=str(whisper_path()))
    whisper_model()
    (whisper_path() / '.ready').touch()
if not piper_path().exists() or not piper_path().with_suffix('.onnx.json').exists():
    piper_path().parent.mkdir(parents=True, exist_ok=True)
    print(f'Downloading Piper voice {settings.local_tts_voice} (first run only)...', flush=True)
    subprocess.run([sys.executable, '-m', 'piper.download_voices',
                    '--data-dir', str(piper_path().parent), settings.local_tts_voice], check=True)
whisper_model()
piper_voice()
print('Local speech models are ready.', flush=True)
