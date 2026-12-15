# Colibri CPU pilot

The [deployment](../../apps/base/colibri/deployment.yaml) runs Qwen3-Coder
30B A3B Q3 on CPU with one inference slot and a 4096-token context. The
10 GiB limit is below the upstream recommendation. Check memory pressure,
pod restarts and latency before increasing context or queue depth.

Clients in the AI namespace use `http://colibri:8000/v1` with model
`qwen3-coder-q3`. Load the bearer key from Secret `colibri-api`, key
`api-key`, using a native Secret reference. Keep this HTTP service internal.
Check the SealedSecret sync condition, then the init container logs and
the Deployment rollout. A ready pod should return 200 on `/health`.
Verify an authenticated chat completion before assigning background work.

The 30 GiB claim holds only a reproducible [GGUF](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF)
and derived metadata. The init container verifies the pinned SHA-256 on
each start and downloads missing or corrupt weights. The server mounts the
cache read-only. No user data belongs here. The cache is excluded from backup
and can be recreated by Flux and the init container after loss. Allow time
and disk space for a 13.8 GB download.

Publish the [image](../../images/colibri/README.md) before updating the
deployment. Update both container references together. On memory pressure
or repeated failures, set replicas to zero through Git and retain the cache.
Roll back upgrades by reverting the image and model pins together.
