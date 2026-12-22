"""Install only the bundled Pocket CPU runtime in this directory. Fully offline."""

import hashlib
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL_HASH = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"
ORT_HASH = "f6243e34d74423bdd1edf0ae9596dd61023b260f546ee17d701723915f06a9f7"
ORT_NAME = "onnxruntime-1.20.1-cp311-cp311-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"


def require(value):
    if not value:
        raise ValueError("invalid_voice_package")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(root):
    for n in ("lock.json", "silero_vad.onnx", ORT_NAME, "Silero-LICENSE"):
        p = root / n
        require(p.is_file() and not p.is_symlink())
    lock = json.loads((root / "lock.json").read_bytes())
    require(
        lock["ort"]["name"] == ORT_NAME
        and lock["ort"]["sha256"] == ORT_HASH == digest((root / ORT_NAME).read_bytes())
    )
    require(
        lock["silero"]["model_sha256"]
        == MODEL_HASH
        == digest((root / "silero_vad.onnx").read_bytes())
    )
    require("Silero Team" in (root / "Silero-LICENSE").read_text())


def install(root):
    verify(root)
    require(
        sys.version_info[:2] == (3, 11)
        and sys.platform == "linux"
        and os.uname().machine == "aarch64"
    )
    vendor = root / "vendor"
    require(not vendor.is_symlink())
    with zipfile.ZipFile(root / ORT_NAME) as whl:
        members = [
            n
            for n in whl.namelist()
            if n.startswith("onnxruntime/")
            and not n.endswith("/")
            and not n.startswith(
                (
                    "onnxruntime/quantization/",
                    "onnxruntime/datasets/",
                    "onnxruntime/tools/",
                    "onnxruntime/transformers/",
                )
            )
        ]
        require(all(".." not in Path(n).parts for n in members))
        require(
            all(
                n in members
                for n in (
                    "onnxruntime/LICENSE",
                    "onnxruntime/ThirdPartyNotices.txt",
                    "onnxruntime/__init__.py",
                )
            )
        )
        if not vendor.exists():
            with tempfile.TemporaryDirectory(dir=root, prefix=".voice-") as temp:
                out = Path(temp) / "output"
                for n in members:
                    whl.extract(n, out)
                out.rename(vendor)
        for n in members:
            p = vendor / n
            require(
                p.resolve() == p and p.is_file() and digest(p.read_bytes()) == digest(whl.read(n))
            )
    sys.path.insert(0, str(vendor))
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    import numpy as np
    import onnxruntime as rt

    require(Path(rt.__file__).resolve().is_relative_to(vendor) and rt.__version__ == "1.20.1")
    opts = rt.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    ses = rt.InferenceSession(
        str(root / "silero_vad.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    y, state = ses.run(
        None,
        dict(
            input=np.zeros((1, 576), "float32"),
            state=np.zeros((2, 1, 128), "float32"),
            sr=np.array(16000, dtype="int64"),
        ),
    )
    require(
        ses.get_providers() == ["CPUExecutionProvider"]
        and y.item() < 0.5
        and state.shape == (2, 1, 128)
    )
    return dict(
        voice="Silero VAD 6.2.0",
        runtime=rt.__version__,
        providers=ses.get_providers(),
        silence=round(y.item(), 5),
    )


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(install(ROOT)))
