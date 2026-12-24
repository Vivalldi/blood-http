# blood-http: an HTTP/1.1 and TLS 1.3 engine in Blood on raw io_uring.
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS build

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates clang-18 curl git lld-18 patch \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s clang-18 /usr/bin/clang && ln -s ld.lld-18 /usr/bin/ld.lld

# The compiler, and with it the standard library.
ARG BLOOD_VERSION=0.0.22
ARG BLOOD_SHA256=f2189452575967f00d754e8a9c67dc6a915f9d8e8110b65514dcf52547e20b7b
RUN curl -fsSL -o /tmp/blood.tar.gz \
        "https://github.com/anomalyco/blood/releases/download/v${BLOOD_VERSION}/blood-${BLOOD_VERSION}-linux-x86_64.tar.gz" \
    && echo "${BLOOD_SHA256}  /tmp/blood.tar.gz" | sha256sum -c - \
    && mkdir /opt/blood && tar -xzf /tmp/blood.tar.gz -C /opt/blood \
    && rm /tmp/blood.tar.gz

WORKDIR /src
COPY fetch-tls.sh tls.patch ./
RUN ./fetch-tls.sh
COPY package.blood package.lock workspace.blood ./
COPY src ./src
RUN PATH="$(dirname "$(find /opt/blood -type f -name blood | head -1)"):$PATH" \
    && blood build bh.main -o /blood-http --lto full --opt 3

FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
COPY --from=build /blood-http /blood-http
EXPOSE 8080 8081
ENTRYPOINT ["/blood-http"]
