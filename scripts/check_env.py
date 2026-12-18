#!/usr/bin/env python3
import argparse
import os
import subprocess
import sys
from pathlib import Path


def check_python_version():
    print("Checking Python version...")
    required_version = (3, 11)
    if sys.version_info < required_version:
        print(
            f"FAIL: Python {required_version[0]}.{required_version[1]}+ required; "
            f"found {sys.version_info.major}.{sys.version_info.minor}."
        )
        return False
    print(f"OK: Python {sys.version_info.major}.{sys.version_info.minor} detected.")
    return True


def check_dependencies():
    print("\nChecking installed dependencies...")
    missing = []
    for mod in ("anthropic", "dotenv", "httpx", "matplotlib", "numpy", "openai", "pandas", "scipy"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        print(
            f"FAIL: Missing dependencies ({', '.join(missing)}). Run 'pip install -r requirements.txt'."
        )
        return False
    print("OK: Core dependencies installed.")
    return True


def check_env_vars(offline: bool = False):
    print("\nChecking environment variables (.env)...")
    if not Path(".env").exists():
        print(
            "WARN: .env file not found (optional for offline verification; copy .env.example to .env for live API runs)."
        )
        return True

    try:
        from dotenv import load_dotenv
    except ImportError:
        print("WARN: python-dotenv not installed; skipping .env check.")
        return True

    load_dotenv(override=True)

    for key in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        if os.getenv(key):
            print(f"OK: {key} configured.")
        else:
            print(f"INFO: {key} not set (optional unless running that provider).")

    if offline:
        print("INFO: --offline specified; skipping live NVIDIA API probe.")
        return True
    return check_nvidia_key_live()


def check_nvidia_key_live():
    """Verify NVIDIA_API_KEY against a live inference call."""
    key = os.getenv("NVIDIA_API_KEY")
    if not key:
        return True

    print("\nVerifying NVIDIA_API_KEY against inference endpoint...")
    try:
        import httpx

        res = httpx.post(
            "https://integrate.api.nvidia.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": "meta/llama-3.1-70b-instruct",
                "messages": [{"role": "user", "content": "ok"}],
                "max_tokens": 1,
                "temperature": 0.0,
            },
            timeout=60,
        )
    except Exception as exc:
        print(f"WARN: Could not reach NVIDIA endpoint ({type(exc).__name__}). Skipping live check.")
        return True

    if res.status_code in (404, 410):
        print(f"WARN: Probe model unavailable (HTTP {res.status_code}) — cannot validate key.")
        return True
    if res.status_code == 200:
        print("OK: NVIDIA_API_KEY accepted for inference.")
        return True
    print(f"FAIL: NVIDIA_API_KEY rejected (HTTP {res.status_code}).")
    return False


def check_k8s():
    print("\nChecking Kubernetes connectivity (optional)...")
    try:
        res = subprocess.run(["kubectl", "cluster-info"], capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            print("OK: kubectl connected to cluster.")
        else:
            print(
                "INFO: kubectl not connected to a cluster (only needed for live chaos/pair capture)."
            )
    except FileNotFoundError:
        print("INFO: kubectl not found (only needed for live chaos/pair capture).")
    return True


def main():
    parser = argparse.ArgumentParser(description="Verify local environment for k8s-llm-rca-bench")
    parser.add_argument("--offline", action="store_true", help="Skip live API inference probe")
    args = parser.parse_args()

    print("k8s-llm-rca-bench: Environment Check")
    print("------------------------------------")

    success = True
    success &= check_python_version()
    success &= check_dependencies()
    success &= check_env_vars(offline=args.offline)
    check_k8s()

    if success:
        print("\nEnvironment ready.")
    else:
        print("\nFix the issues above before running live evaluations.")
        sys.exit(1)


if __name__ == "__main__":
    main()
