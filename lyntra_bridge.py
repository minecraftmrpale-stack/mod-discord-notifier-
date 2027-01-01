"""
Bridge between Python (VillagerAI v2.0) and the Lyntra 1.1 high-speed/precision
ISO C23 math kernel (`villager_core.lyn` -> `villager_core.c`).

- On hosts with `gcc` / `clang` / `cc` (e.g. Linux/Render), compiles `villager_core.c`
  once into a tiny native shared library (`villager_core_api.so`) and calls the
  Lyntra-generated C23 functions via `ctypes`.
- If no C compiler is available, falls back transparently to identical pure-Python
  IEEE-754 math so the bot never crashes.
"""

import ctypes
import math
import os
import shutil
import subprocess
import tempfile

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_C_SOURCE = os.path.join(_BASE_DIR, "villager_core.c")
_EXT = ".dll" if os.name == "nt" else ".so"
_LIB_PATH = os.path.join(_BASE_DIR, f"villager_core_api{_EXT}")

_WRAPPER_C = """
#include <stdint.h>
#include "villager_core.c"

#ifdef _WIN32
#define LYN_EXPORT __declspec(dllexport)
#else
#define LYN_EXPORT __attribute__((visibility("default")))
#endif

LYN_EXPORT float lyn_irt_2pl_prob(float theta, float a, float b) {
    return lm0_core_irt_2pl_prob(theta, a, b);
}

LYN_EXPORT float lyn_irt_fisher_info(float theta, float a, float b) {
    return lm0_core_irt_fisher_info(theta, a, b);
}

LYN_EXPORT float lyn_ucb1_score(float q_mean, float total_n, float arm_n, float c_explore) {
    return lm0_core_ucb1_score(q_mean, total_n, arm_n, c_explore);
}

LYN_EXPORT float lyn_cosine_sim_batch(const float *a, const float *b, int32_t count) {
    return lm0_core_cosine_sim_batch(a, count, b, count, count);
}
"""

_LIB = None
BACKEND = "python_fallback"


def _load_or_build() -> None:
    global _LIB, BACKEND
    if not os.path.exists(_C_SOURCE):
        return

    # Load prebuilt library if present
    if os.path.exists(_LIB_PATH):
        try:
            _LIB = ctypes.CDLL(_LIB_PATH)
            _configure_signatures(_LIB)
            BACKEND = "lyntra_c23"
            return
        except Exception:
            _LIB = None

    # Otherwise try to compile once using any available C compiler
    compiler = next((c for c in ("gcc", "clang", "cc") if shutil.which(c)), None)
    if not compiler:
        return

    try:
        with tempfile.TemporaryDirectory() as tmp:
            wrap_c = os.path.join(tmp, "villager_core_wrap.c")
            with open(wrap_c, "w", encoding="utf-8") as f:
                f.write(_WRAPPER_C)
            cmd = [
                compiler,
                "-O3",
                "-shared",
                "-fPIC",
                "-I", _BASE_DIR,
                wrap_c,
                "-lm",
                "-o", _LIB_PATH,
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        _LIB = ctypes.CDLL(_LIB_PATH)
        _configure_signatures(_LIB)
        BACKEND = "lyntra_c23"
    except Exception:
        _LIB = None
        BACKEND = "python_fallback"


def _configure_signatures(lib: ctypes.CDLL) -> None:
    lib.lyn_irt_2pl_prob.argtypes = [ctypes.c_float, ctypes.c_float, ctypes.c_float]
    lib.lyn_irt_2pl_prob.restype = ctypes.c_float

    lib.lyn_irt_fisher_info.argtypes = [ctypes.c_float, ctypes.c_float, ctypes.c_float]
    lib.lyn_irt_fisher_info.restype = ctypes.c_float

    lib.lyn_ucb1_score.argtypes = [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    lib.lyn_ucb1_score.restype = ctypes.c_float

    lib.lyn_cosine_sim_batch.argtypes = [
        ctypes.POINTER(ctypes.c_float),
        ctypes.POINTER(ctypes.c_float),
        ctypes.c_int32,
    ]
    lib.lyn_cosine_sim_batch.restype = ctypes.c_float


_load_or_build()


def irt_2pl_prob(theta: float, a: float, b: float) -> float:
    if _LIB is not None:
        return float(_LIB.lyn_irt_2pl_prob(theta, a, b))
    z = max(-12.0, min(12.0, a * (theta - b)))
    return 1.0 / (1.0 + math.exp(-z))


def irt_fisher_info(theta: float, a: float, b: float) -> float:
    if _LIB is not None:
        return float(_LIB.lyn_irt_fisher_info(theta, a, b))
    p = irt_2pl_prob(theta, a, b)
    return (a * a) * p * (1.0 - p)


def ucb1_score(q_mean: float, total_n: float, arm_n: float, c_explore: float = 0.7) -> float:
    if _LIB is not None:
        return float(_LIB.lyn_ucb1_score(q_mean, total_n, arm_n, c_explore))
    safe_arm = max(1.0, float(arm_n))
    safe_tot = max(2.0, float(total_n))
    return q_mean + c_explore * math.sqrt(math.log(safe_tot) / safe_arm)


def cosine_sim(vec_a: list[float], vec_b: list[float]) -> float:
    n = min(len(vec_a), len(vec_b))
    if n <= 0:
        return 0.0
    if _LIB is not None:
        arr_t = ctypes.c_float * n
        ca = arr_t(*vec_a[:n])
        cb = arr_t(*vec_b[:n])
        return float(_LIB.lyn_cosine_sim_batch(ca, cb, n))
    dot = sum(vec_a[i] * vec_b[i] for i in range(n))
    na = sum(vec_a[i] * vec_a[i] for i in range(n))
    nb = sum(vec_b[i] * vec_b[i] for i in range(n))
    denom = math.sqrt(na * nb)
    return 0.0 if denom <= 1e-8 else (dot / denom)
