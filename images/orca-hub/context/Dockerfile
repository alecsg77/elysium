FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd AS unpack
ARG ORCA_VERSION=1.4.266
ARG ORCA_SHA256=a45ca96d3c781b78231d5af2cd534149607d05df9c5b9fdcd545fe6c87ee88b5
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /tmp/orca
RUN asset=orca-server-linux-x64.tar.gz \
    && curl -fsSL "https://github.com/stablyai/orca/releases/download/v${ORCA_VERSION}/$asset" -o "$asset" \
    && printf '%s  %s\n' "$ORCA_SHA256" "$asset" | sha256sum --check --strict \
    && mkdir server \
    && tar -xzf "$asset" --strip-components=1 -C server \
    && test -x server/bin/orca-ide

FROM ghcr.io/coder/coder:v2.40.1@sha256:6b9775ff95e561d6ed4777fc14be397682d0c5e91673e40e3e7c84eb31f06cf5 AS coder
FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git openssh-client procps tini \
    && rm -rf /var/lib/apt/lists/* \
    && usermod -l coder -d /home/coder -m ubuntu
COPY --from=unpack /tmp/orca/server /opt/orca
COPY --from=coder /opt/coder /usr/local/bin/coder
COPY start.sh /usr/local/bin/start-orca
RUN chmod 0755 /usr/local/bin/start-orca \
    && ln -s /opt/orca/bin/orca-ide /usr/local/bin/orca-ide
ENV HOME=/home/coder \
    ORCA_USER_DATA_PATH=/home/coder/.config/orca
USER coder
WORKDIR /home/coder
RUN coder version
EXPOSE 6768
ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/usr/local/bin/start-orca"]
