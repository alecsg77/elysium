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

ARG CODER_VERSION=2.40.2
ARG CODER_SHA256=45cced9f3ee93111ebc88b3d38cf0a0d85b0e3bb83a66c1bea9fa8af55ceda6b
RUN asset="coder_${CODER_VERSION}_linux_amd64.tar.gz" \
    && curl -fsSL "https://github.com/coder/coder/releases/download/v${CODER_VERSION}/$asset" -o "$asset" \
    && printf '%s  %s\n' "$CODER_SHA256" "$asset" | sha256sum --check --strict \
    && tar -xzf "$asset" ./coder

FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl git openssh-client procps tini \
    && rm -rf /var/lib/apt/lists/* \
    && usermod -l coder -d /home/coder -m ubuntu
COPY --from=unpack /tmp/orca/server /opt/orca
COPY --from=unpack /tmp/orca/coder /usr/local/bin/coder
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
