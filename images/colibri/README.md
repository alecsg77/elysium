# Colibri

The [upstream Linux release](https://github.com/JustVugg/colibri/releases/tag/v2.4.0)
includes the qwen36 engine and GGUF importer. The upstream slim build only
includes GLM. This CPU image requires x86-64-v3. It runs as UID 1000 and
contains no weights.

Mount a prepared model directory at `/model`. The default command reports model
information. For the OpenAI-compatible API, supply `COLI_API_KEY` from a Secret
and pass `serve --host 0.0.0.0 --port 8000`. Use a trusted internal network.

For updates, refresh the release version, archive digest and both upstream
notice digests in the Dockerfile. Bump VERSION per the [catalog](../README.md).
CI checks the launcher and importer. Verify inference separately on the cluster.
