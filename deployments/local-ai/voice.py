import numpy as np
import torch
from funasr import AutoModel
from funasr.utils.postprocess_utils import rich_transcription_postprocess


def load(models):
    torch.set_num_threads(4)
    model = AutoModel(model=str(models / 'iic/SenseVoiceSmall'), device="cpu",
                      disable_update=True, trust_remote_code=False, disable_pbar=True)

    def recognize(path, pcm):
        if path != "/asr" or not 320 <= len(pcm) <= 32000 * 60 or len(pcm) % 2:
            raise ValueError("expected up to 60 seconds of mono PCM16 at 16 kHz")
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        results = model.generate(input=samples, cache={}, language="auto", use_itn=True)
        return {"text": rich_transcription_postprocess(results[0]["text"]).strip()}

    return recognize
