import os
import sys
from pathlib import Path

_DLL_HANDLES: list[object] = []


def configure_cuda_dlls() -> None:
    """Expose pip-installed CUDA libraries to Windows' DLL loader."""
    if sys.platform != "win32" or _DLL_HANDLES:
        return

    site_packages = Path(__file__).resolve().parents[2] / ".venv" / "Lib" / "site-packages"
    directories = [
        site_packages / "nvidia" / "cublas" / "bin",
        site_packages / "nvidia" / "cudnn" / "bin",
        site_packages / "nvidia" / "cuda_nvrtc" / "bin",
    ]
    available = [directory for directory in directories if directory.is_dir()]
    if not available:
        return

    os.environ["PATH"] = os.pathsep.join(
        [*(str(directory) for directory in available), os.environ.get("PATH", "")]
    )
    _DLL_HANDLES.extend(os.add_dll_directory(str(directory)) for directory in available)
