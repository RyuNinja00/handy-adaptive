"""Optional local frame classifier. Download only during explicit setup. No media leaves this module."""
import hashlib
import io
import os
from pathlib import Path
import time
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
MODELS = Path(os.environ.get("HANDY_MODEL_DIR") or ROOT / ".hybrid" / "models")
BACKBONE = "vit_large_patch16_dinov3.lvd1689m"
FILES = {
    "head.pt": ("gooner-dan/jav-act-classifier", "b5aa826906e60cbf7a9ebbd535ac86123276cfcf",
                "frame_act_head.pt", "1bf90d2e2801aa43c9314a99256ae06fec56d1d5c33b6f863a5a9addb1d98e63"),
    "model.safetensors": ("timm/" + BACKBONE, "30c1109559f65dea34316b0d4842d35c5771fe11",
                          "model.safetensors", "45172f209c9583c40538afc26b60a07033e6fcc2e8c30228338e6b2e932e7941"),
}
VERSION = "jav-v1-" + "-".join(item[-1][:12] for item in FILES.values())


def verified(path, digest):
    if not path.is_file():
        return False
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest() == digest


def weights(download=False):
    for name, (repo, rev, filename, sha) in FILES.items():
        dst = MODELS / name
        if verified(dst, sha):
            continue
        if not download:
            raise RuntimeError(f"Missing or incorrect {name}. Open Advanced options in Start Trainer and choose Repair.")
        MODELS.mkdir(exist_ok=True, parents=True)
        part = dst.with_suffix(".part")
        print(f"Downloading {repo}/{filename}", flush=True)
        try:
            for attempt in range(3):
                try:
                    with urllib.request.urlopen(f"https://huggingface.co/{repo}/resolve/{rev}/{filename}",
                                                timeout=120) as r, part.open("wb") as out:
                        for i, chunk in enumerate(iter(lambda: r.read(1024 * 1024), b"")):
                            out.write(chunk)
                            if i % 100 == 0:
                                print(f"  {i} MiB", flush=True)
                    if not verified(part, sha):
                        raise OSError(f"Checksum failed for {name}.")
                    os.replace(part, dst)
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(2)
        finally:
            part.unlink(missing_ok=True)


class Classifier:
    def __init__(self, device="cpu"):
        weights()
        import torch
        import timm
        from safetensors.torch import load_file
        from PIL import Image, ImageOps
        from torchvision.transforms.functional import to_tensor, normalize
        if device not in ("cpu", "cuda"):
            raise ValueError("Use cpu or cuda.")
        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA unavailable. Use CPU mode or install the GPU package.")
        if device == "cpu":
            torch.set_num_threads(min(6, torch.get_num_threads()))
        self.device = device
        self.mirror = True
        self.version = VERSION + "-" + device
        self.torch = torch
        self.dtype = (torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16) if device == "cuda" else torch.float32
        head = torch.load(MODELS / "head.pt", map_location="cpu", weights_only=True)
        self.classes = head["classes"]
        height, width = head["crop"]
        net = timm.create_model(BACKBONE, pretrained=False, num_classes=0, img_size=(height, width))
        net.load_state_dict(load_file(str(MODELS / "model.safetensors")), strict=True)
        with torch.no_grad():
            lora = head["lora"]
            for key, a in lora.items():
                if key.endswith(".A"):
                    layer = net.get_submodule(key[:-2])
                    layer.weight.addmm_(lora[key[:-2] + ".B"], a, alpha=head["lora_scale"])
        self.net = net.eval().to(device=device, dtype=self.dtype)
        self.mu = head["mu"].to(device)
        self.sd = head["sd"].clamp_min(1e-6).to(device)
        self.w = head["head"]["1.weight"].to(device)
        self.b = head["head"]["1.bias"].to(device)

        def transform(jpeg):
            with Image.open(io.BytesIO(jpeg)) as src:
                rgb = ImageOps.fit(src.convert("RGB"), (width, height), method=Image.Resampling.BICUBIC)
                return normalize(to_tensor(rgb), [0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
        self.transform = transform

    def score(self, frames):
        """Separate sigmoid output per class for each frame. Keep register tokens out of the patch mean."""
        torch = self.torch
        rows, vectors = [], []
        self.descriptor = None
        with torch.inference_mode():
            for offset in range(0, len(frames), 2):
                batch = torch.stack([self.transform(fr) for fr in frames[offset:offset+2]]).to(self.device, self.dtype)
                x = self.net.forward_features(torch.cat((batch, batch.flip(-1))) if self.mirror else batch)
                feats = torch.cat((x[:, 0], x[:, self.net.num_prefix_tokens:].mean(1)), -1).float()
                if self.mirror:
                    feats = sum(feats.chunk(2)) * 0.5
                z = (feats - self.mu) / self.sd
                vectors.append(z)
                logits = torch.nn.functional.linear(z, self.w, self.b)
                if not torch.isfinite(logits).all().item():
                    raise RuntimeError("Nonfinite specialist result. Retry on CPU.")
                rows.extend(dict(zip(self.classes, row)) for row in logits.sigmoid().tolist())
            if vectors:
                # Pool the normalized LoRA features before binarizing. No second network pass.
                import numpy as np
                bits = torch.cat(vectors).mean(0).gt(0).cpu().numpy()
                self.descriptor = int.from_bytes(np.packbits(bits, bitorder="little").tobytes(), "little")
        return rows


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--download"]:
        weights(download=True)
    else:
        from PIL import Image
        jpeg = io.BytesIO()
        Image.new("RGB", (640, 360), "gray").save(jpeg, "JPEG")
        classifier = Classifier(sys.argv[1] if len(sys.argv) > 1 else "cpu")
        scores = classifier.score([jpeg.getvalue()])
        if len(scores) != 1 or len(scores[0]) != 14:
            sys.exit("Unexpected classifier output.")
        print("Specialist ready. All 14 output scores are finite.")
