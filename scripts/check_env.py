#!/usr/bin/env python3
import os
import subprocess
import sys
from pathlib import Path


def check_python_version():
    print("🔍 Checking Python version...")
    required_version = (3, 9)
    if sys.version_info < required_version:
        print(
            f"❌ Python {required_version[0]}.{required_version[1]}+ is required. Found {sys.version_info.major}.{sys.version_info.minor}."
        )
        return False
    print(f"✅ Python {sys.version_info.major}.{sys.version_info.minor} detected.")
    return True


def check_env_vars():
    print("\n🔍 Checking environment variables (.env)...")
    if not Path(".env").exists():
        print("❌ .env file not found. Please copy .env.example to .env and fill in your keys.")
        return False

    from dotenv import load_dotenv

    load_dotenv(override=True)

    keys = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "NVIDIA_API_KEY"]
    for key in keys:
        if os.getenv(key):
            print(f"✅ {key} found.")
        else:
            print(f"⚠️ {key} missing (some models will not work).")
            # We don't return False here as you might only need one provider
    return check_nvidia_key_live()


def check_nvidia_key_live():
    """A key that is merely *present* is not a key that works.

    Verify NVIDIA_API_KEY against a real inference call. Note that the
    /v1/models listing succeeds even for a key with no inference entitlement,
    so listing models is not a valid check.
    """
    key = os.getenv("NVIDIA_API_KEY")
    if not key:
        return True  # nothing to validate; other providers may be configured

    # Probe with a model verified reachable on 2026-08-02. Do NOT probe
    # mistralai/mistral-7b-instruct-v0.3 or meta/llama-3.3-70b-instruct: both are
    # in the benchmark and both are currently unservable (404 / timeout), so a
    # failure there says nothing about the key.
    print("\n🔍 Verifying NVIDIA_API_KEY can actually run inference...")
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
        print(
            f"⚠️ Could not reach the NVIDIA endpoint ({type(exc).__name__}). Skipping live check."
        )
        return True

    if res.status_code in (404, 410):
        # The probe model was retired, not a key problem. Say so rather than
        # blaming the credential.
        print(f"⚠️ Probe model unavailable (HTTP {res.status_code}) — cannot validate the key.")
        print("   Update the probe model in scripts/check_env.py.")
        return True

    if res.status_code == 200:
        print("✅ NVIDIA_API_KEY accepted for inference.")
        return True
    print(f"❌ NVIDIA_API_KEY is present but rejected for inference (HTTP {res.status_code}).")
    print("   Benchmark runs will fail. Check the key's credits/entitlements.")
    return False


def check_dependencies():
    print("\n🔍 Checking installed dependencies...")
    try:
        import anthropic
        import httpx
        import openai
        import pandas

        print("✅ Core dependencies (openai, anthropic, pandas, httpx) found.")
    except ImportError as e:
        print(f"❌ Missing dependency: {e.name}. Run 'pip install -r requirements.txt'.")
        return False
    return True


def check_k8s():
    print("\n🔍 Checking Kubernetes connectivity (optional)...")
    try:
        res = subprocess.run(["kubectl", "cluster-info"], capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            print("✅ kubectl connected to cluster.")
        else:
            print("⚠️ kubectl not connected to a cluster. Chaos tasks will fail.")
    except FileNotFoundError:
        print("⚠️ kubectl not found. Infrastructure tasks will fail.")
    return True


def main():
    print("==============================================")
    print("  k8s-llm-rca-bench: Environment Doctor  ")
    print("==============================================\n")

    success = True
    success &= check_python_version()
    success &= check_dependencies()
    success &= check_env_vars()
    check_k8s()

    print("\n--- Summary ---")
    if success:
        print("🚀 Environment looks good! You are ready to benchmark.")
    else:
        print("🔧 Please fix the issues above before running.")
        sys.exit(1)


if __name__ == "__main__":
    main()
