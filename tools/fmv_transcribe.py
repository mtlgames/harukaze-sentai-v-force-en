"""Transcribe the voiced FMVs (ZMOV/VF*.STR) to timed Japanese for the subtitle script.

    python -X utf8 tools/fmv_transcribe.py [--vad] [VF001 ...]    -> work/fmv/<id>.wav, <id>.ja.tsv, all.ja.tsv

Reads the dumpsxiso unpack (2336-byte sectors, padded to 2352 for ffmpeg's psxstr demuxer). faster-whisper large-v3 with
VAD off (short shouts over music go missing with it on). all.ja.tsv: id, start, end (seconds), no_speech, avg_logprob, text.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "tools"))
from skill import SKILL  # noqa: E402

sys.path.append(str(Path(SKILL) / "scripts"))
import str2352  # noqa: E402

OUT = ROOT / "work/fmv"
PROMPT = ("はるかぜ戦隊Vフォース。葵奈月、葵美月、葵華月、織田雪菜、吉崎えり子、イクト、レグルス、アルタミラ、"
          "エチュード2、バスクキール帝国、ガイチ、ギモス、ステラ、モラレイ、ZAX、VRS、グラスターズ、金星。")


def movies():
    found = {}
    for d in (1, 2, 3):
        for p in sorted((ROOT / f"work/unpack/disc{d}/tree/ZMOV").glob("VF*.STR")):
            found.setdefault(p.stem, p)
    return dict(sorted(found.items()))


def to_wav(src, wav):
    tmp = wav.with_suffix(".2352.str")
    subprocess.run([sys.executable, "-X", "utf8", str2352.__file__, str(src), str(tmp)], check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "psxstr", "-i", str(tmp), "-vn", "-ac", "1", "-ar", "16000",
                    str(wav)], check=True)
    tmp.unlink()


def main(ids):
    import wave
    vad = "--vad" in ids  # second listen for windows the first pass filled with stock phrases -> <id>.vad.tsv
    ids = [i for i in ids if i != "--vad"]
    # GPU DLLs: pip install --target work/cuda nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*", or CUDA_DLLS=<folder with nvidia/>
    for d in Path(os.environ.get("CUDA_DLLS", ROOT / "work/cuda")).glob("nvidia/*/bin"):
        os.environ["PATH"] = f"{d}{os.pathsep}{os.environ['PATH']}"
    from faster_whisper import WhisperModel
    import numpy as np
    OUT.mkdir(parents=True, exist_ok=True)
    todo = {k: p for k, p in movies().items() if not ids or k in ids}
    assert todo, "no VF*.STR under work/unpack: run build.py first"
    model = None
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda m: to_wav(todo[m], OUT / f"{m}.wav"), [m for m in todo if not (OUT / f"{m}.wav").exists()]))
    for mid in todo:
        tsv = OUT / f"{mid}.{'vad' if vad else 'ja'}.tsv"
        if tsv.exists() and not ids:
            continue
        wav = OUT / f"{mid}.wav"
        model = model or WhisperModel("large-v3", device="cuda", compute_type="int8_float16")
        with wave.open(str(wav)) as w:  # samples, not a path: faster-whisper's PyAV call breaks on some PyAV versions
            audio = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        segs, _ = model.transcribe(audio, language="ja", vad_filter=vad, beam_size=5, word_timestamps=True,
                                   condition_on_previous_text=False, initial_prompt=PROMPT)
        rows = [f"{mid}\t{s.start:.2f}\t{s.end:.2f}\t{s.no_speech_prob:.2f}\t{s.avg_logprob:.2f}\t{s.text.strip()}" for s in segs]
        tsv.write_text("".join(r + "\n" for r in rows), encoding="utf-8", newline="\n")
        print(mid, len(rows), flush=True)
    parts = [(OUT / f"{m}.ja.tsv") for m in movies()]
    (OUT / "all.ja.tsv").write_text("".join(p.read_text(encoding="utf-8") for p in parts if p.exists()),
                                    encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
