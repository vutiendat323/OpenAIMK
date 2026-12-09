"""`face_tensorrt_cache` reaches SCRFD, the embedder and the lip reader (2026-12-06)."""

from Visual import main as visual_main
from Visual.config import Config


def test_the_face_tensorrt_cache_is_off_by_default():
    assert Config().face_tensorrt_cache == ""  # the CUDA EP unless a host asks for TensorRT


def test_each_face_model_gets_its_own_engine_directory(tmp_path, monkeypatch):
    built = {}

    def recorder(name):
        class Model:
            def __init__(self, *args, **kwargs):
                built[name] = kwargs.get("tensorrt_cache")

            def warmup(self):
                pass

        return Model

    import Visual.infrastructure.faces.embedder as embedder
    import Visual.infrastructure.faces.lips as lips

    monkeypatch.setattr(visual_main, "SCRFDFaceDetector", recorder("scrfd"))
    monkeypatch.setattr(embedder, "FaceEmbedder", recorder("embedder"))
    monkeypatch.setattr(lips, "LipReader", recorder("lips"))
    cfg = Config(face_tensorrt_cache=str(tmp_path / "face_trt16"), spoof_enabled=False,
                 async_depth=False, asd_provider="none", sync_provider="none")
    monkeypatch.setattr(visual_main.os.path, "isfile", lambda path: True)
    visual_main.build_models(cfg)
    assert built == {name: str(tmp_path / "face_trt16" / name)
                     for name in ("scrfd", "embedder", "lips")}
    built.clear()
    visual_main.build_models(Config(spoof_enabled=False, async_depth=False, asd_provider="none",
                                    sync_provider="none"))
    assert built == {"scrfd": None, "embedder": None, "lips": None}
