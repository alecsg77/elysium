FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd AS unpack
ARG COLIBRI_VERSION=2.4.0
ADD --checksum=sha256:0391c357e8100bdc45c31dfa90aca9968a8012fd359171c6fd174b49ce105a76 https://github.com/JustVugg/colibri/releases/download/v${COLIBRI_VERSION}/colibri-v${COLIBRI_VERSION}-linux-x86_64.tar.gz /tmp/colibri.tar.gz
WORKDIR /opt/colibri
RUN tar xzf /tmp/colibri.tar.gz --exclude=colibri-desktop
ADD --chmod=644 --checksum=sha256:c8a3ae98b85c30294ac8adeea94360dc25264dea0786a3d1ab0b48a4bc31b001 https://raw.githubusercontent.com/JustVugg/colibri/v${COLIBRI_VERSION}/NOTICE ./NOTICE
ADD --chmod=644 --checksum=sha256:d7fa8b80993fb9265de3a3ee8e9b67c6d56ea0a2499458b88791181cfd982973 https://raw.githubusercontent.com/JustVugg/colibri/v${COLIBRI_VERSION}/THIRD_PARTY_NOTICES.md ./THIRD_PARTY_NOTICES.md

FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl python3 libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/colibri
COPY --from=unpack /opt/colibri/ ./
ENV COLI_MODEL=/model PYTHONUNBUFFERED=1
USER 1000:1000
RUN python3 coli --version && python3 coli serve --help >/dev/null \
    && python3 tools/gguf_import.py --help >/dev/null && test -x qwen36 && test -r tools/gguf_link.py
EXPOSE 8000
ENTRYPOINT ["python3", "/opt/colibri/coli"]
CMD ["info"]
