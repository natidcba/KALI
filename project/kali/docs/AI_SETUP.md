# KALI AI provider setup

The control plane already supports an optional Ollama provider. It is deliberately disabled by default, so KALI never silently assumes a model is installed or running.

## Enable local AI on the PC hosting the control plane

1. Install Ollama on the trusted Windows PC and make sure its local service is running.
2. Pull a small starter model:

```powershell
ollama pull llama3.2:3b
```

3. In the same PowerShell session used to start the KALI control plane, set:

```powershell
$env:KALI_AI_PROVIDER = "ollama"
$env:KALI_OLLAMA_ENDPOINT = "http://127.0.0.1:11434"
$env:KALI_OLLAMA_MODEL = "llama3.2:3b"
```

4. Start the KALI control plane from that session. The control plane reads these variables when it starts. Restart it after changing the provider or model.

The Ollama endpoint should remain bound to loopback on the PC. Do not expose its unauthenticated API port to the public internet or an untrusted network. The phone talks to the KALI control plane over its signed API; it does not connect directly to Ollama.

## Resource notes

- A 3B model is a practical first test for a PC with limited GPU memory, but it may use system RAM and CPU and can respond slowly.
- Close other GPU-heavy applications if inference is slow. A larger model is not automatically better on constrained hardware.
- The provider timeout is currently 60 seconds. First model startup can be slower while Ollama loads the model.
- If Ollama is unavailable, KALI visibly falls back to its deterministic command planner. It must not claim that a model response or proposed PC action succeeded.
- Model output can only create validated action proposals. The phone and PC permission checks, explicit confirmations, and local execution policy remain in force.

## Voice

Speech recognition and speech output use Android's installed services. The selected English voice is a device TTS voice; Ollama does not generate the spoken voice. The app's current voice interface is push-to-talk, not an always-listening wake-word service.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `KALI_AI_PROVIDER` | `none` | Set to `ollama` to enable local model inference |
| `KALI_OLLAMA_ENDPOINT` | `http://127.0.0.1:11434` | Local Ollama API endpoint |
| `KALI_OLLAMA_MODEL` | `llama3.2:3b` | Model name available to Ollama |
