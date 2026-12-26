"""Interactive Windows installer and launcher. Only setup makes download requests."""
from pathlib import Path
import os
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".hybrid"
PY = HOME / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
DEVICE = HOME / "device.txt"
TRAINER = ROOT / "trainer" / "trainer.py"
CHECK = TRAINER.with_name("specialist.py")


def run(*cmd):
    subprocess.run(list(map(str, cmd)), cwd=ROOT, check=True)


def setup(device):
    if not (3, 10) <= sys.version_info[:2] <= (3, 13) or sys.maxsize <= 2**32:
        sys.exit("Setup supports 64-bit Python 3.10 through 3.13. Try py -3.12 trainer/hybrid_setup.py")
    print("Setup installs PyTorch and timm in .hybrid/venv and downloads 1.22 GB of weights.")
    print("Review the DINOv3 terms and classifier information before installing.")
    print("https://huggingface.co/timm/vit_large_patch16_dinov3.lvd1689m/blob/main/LICENSE.md")
    print("https://huggingface.co/gooner-dan/jav-act-classifier")
    if input("Install the local classifier and dependencies? [y/N] ").lower().strip() != "y":
        return False
    install(device)
    return True


def install(device, execute=run, progress=print):
    if device not in ("cpu", "cuda"):
        raise ValueError("Choose CPU or CUDA.")
    progress("1/4   Preparing a private Python environment")
    HOME.mkdir(exist_ok=True)
    DEVICE.unlink(missing_ok=True)
    execute(sys.executable, "-m", "venv", PY.parents[1])
    progress("2/4   Installing PyTorch and video tools. The first download may take several minutes.")
    index = "cpu" if device == "cpu" else "cu128"
    execute(PY, "-m", "pip", "install", "--upgrade", "pip")
    execute(PY, "-m", "pip", "install", "--index-url", "https://download.pytorch.org/whl/" + index,
        "torch==2.10.0+" + index, "torchvision==0.25.0+" + index)
    execute(PY, "-m", "pip", "install", "numpy>=1.26,<3", "timm==1.0.32", "safetensors>=0.5.3", "pillow>=11", "imageio-ffmpeg==0.6.0")
    progress("3/4   Downloading and verifying the two model files")
    execute(PY, CHECK, "--download")
    progress("4/4   Checking the classifier with a test image")
    execute(PY, CHECK, device)
    DEVICE.write_text(device, encoding="ascii")


def main():
    print("Handy Adaptive | Hybrid trainer")
    print("Keep LM Studio running locally on port 1234. Close other trainers using this cache.")
    if not PY.is_file() or not DEVICE.exists():
        print("First run. CPU mode leaves GPU memory for LM Studio.")
        if not setup("cuda" if input("1 CPU [default]   2 NVIDIA CUDA 12.8   ").strip() == "2" else "cpu"):
            return
    device = DEVICE.read_text(encoding="ascii").strip()
    print(f"Frame classifier on {device}. The vision server is separate.")
    print("1  Recheck existing pairs and train new ones")
    print("2  Train new pairs only")
    print("3  Benchmark both decisions on your checked labels")
    print("4  Review labels without loading either model")
    print("5  Repair setup or switch device")
    choice = input("Choose 1 to 5, or Enter to exit: ").strip()
    if choice == "5":
        setup("cuda" if input("1 CPU [default]   2 NVIDIA CUDA 12.8   ").strip() == "2" else "cpu")
        return
    if choice == "4":
        run(PY, TRAINER, "review")
        return
    if choice not in {"1", "2", "3"}:
        return
    # The Windows launcher defaults to a local endpoint, even if a cloud URL is set in the shell.
    os.environ["VLM_URL"] = "http://localhost:1234/v1"
    if choice == "3":
        report = HOME / time.strftime("comparison-%Y%m%d-%H%M%S.json")
        run(PY, TRAINER, "benchmark", "--hybrid", "--device", device, "--report", report)
        print(f"Comparison saved to {report}")
    else:
        run(PY, TRAINER, "guided", "--hybrid", "--device", device, *(["--recheck"] if choice == "1" else []))


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Stopped.")
    except subprocess.CalledProcessError as err:
        sys.exit(f"Command exited with code {err.returncode}. See the message above.")
