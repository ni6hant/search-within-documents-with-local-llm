"""Live LM Studio smoke test. Run only while LM Studio is serving a model."""

import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:1234/v1"
MODEL = "nvidia/nemotron-3-nano-4b"


def main():
    try:
        with urllib.request.urlopen(f"{BASE}/models", timeout=5) as response:
            models = json.loads(response.read().decode())["data"]
    except (urllib.error.URLError, OSError) as exc:
        print(f"LM Studio unreachable: {exc}")
        print("Start LM Studio and load a model, then rerun this script.")
        return 1

    ids = [m["id"] for m in models]
    print("Available models:", ids)
    print("Configured model:", MODEL, "loaded:", MODEL in ids)

    payload = json.dumps({
        "model": MODEL if MODEL in ids else ids[0],
        "messages": [
            {"role": "system", "content": "Answer briefly."},
            {"role": "user", "content": "Reply with the single word: ready"},
        ],
        "max_tokens": 24,
        "temperature": 0.1,
        "stream": False,
    }).encode()
    request = urllib.request.Request(
        f"{BASE}/chat/completions", data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = json.loads(response.read().decode())
    except Exception as exc:
        print(f"Generation failed: {type(exc).__name__}: {exc}")
        return 1

    print("Response:", data["choices"][0]["message"]["content"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
