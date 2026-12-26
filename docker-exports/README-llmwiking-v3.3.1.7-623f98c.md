# LLMWikiNG 3.3.1.7 — UGreen NAS Export

Image archive for `linux/amd64`, built from GitHub `origin/main` commit `623f98c`.

## Why the first container showed an empty wiki

The running UGreen container had its bind mounts at `docker/llmwiking-1/app_wikis` and `docker/llmwiking-1/app_data`. The existing installation supplied by the user is in the distinct directory `docker/llmwiking-llmwiking-1/`. NAS inspection showed that the wrong `llmwiking-1/app_wikis` mount contains only two Markdown files and no main pages, while `llmwiking-llmwiking-1/app_wikis` contains 16 registered wikis (plus the special `all` directory), 3,119 Markdown files, and 55 pages in `main`. The previous generic Compose defaults pointed elsewhere and did not verify mounts before startup.

## Existing NAS directories used by this Compose file

The companion Compose file now mounts the user's existing project directory:

- `/volume1/docker/llmwiking-llmwiking-1/app_wikis` -> `/app/wikis`
- `/volume1/docker/llmwiking-llmwiking-1/app_data` -> `/app/data`
- `/volume1/docker/llmwiking-llmwiking-1/app_raw` -> `/app/raw`
- `/volume1/docker/llmwiking-llmwiking-1/app_output_docs` -> `/app/output_docs`
- `config_tailscale/` and `var_lib_tailscale/` stay attached for Tailscale state

The Compose command validates that `app_data/wikis.json`, the main wiki index, main wiki pages, and all registered wiki directories exist before it starts the app. If a wrong or empty directory is selected, startup stops with an explicit mount error rather than showing an empty wiki. It does not copy, move, or delete wiki content.

## Import

Copy the archive, checksum, and this Compose file to the NAS, then run in their directory:

```bash
sha256sum -c llmwiking-v3.3.1.7-623f98c-py315-linux-amd64.tar.sha256
docker load -i llmwiking-v3.3.1.7-623f98c-py315-linux-amd64.tar
docker compose -f docker-compose-llmwiking-v3.3.1.7-623f98c.yml up -d --force-recreate
```

The Compose project name is `llmwiking`; this preserves the usual generated service container name `llmwiking-1`. Check the UGreen project’s published port/reverse-proxy setting if its WebUI is exposed through a port other than `8082`.

## Verification scope

Build, archive checksum, local image load, health endpoint, and isolated bind-mount reads were verified on the build host. The NAS data paths were read through the user-provided SMB share to identify the correct source directories, but this Compose file has not yet been applied on the NAS. NAS permissions, TUN support, and its reverse proxy were not modified or validated by starting a replacement container.
