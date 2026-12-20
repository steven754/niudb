FROM node:22-bookworm-slim AS ui
WORKDIR /ui
COPY ui/package*.json ./
RUN npm ci
COPY ui/ .
RUN npm run build

FROM rust:1-bookworm AS code
WORKDIR /build
COPY Cargo.toml Cargo.lock ./
COPY src/ src/
RUN cargo build --release --locked && strip target/release/niudb

FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates postgresql-client-17 mariadb-client && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir backups && chown 10001:10001 backups
COPY --from=ui /ui/dist ui/dist
COPY --from=code /build/target/release/niudb /usr/local/bin/
COPY driver.py .
USER 10001:10001
ENV LISTEN=0.0.0.0:8099 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8099
CMD ["niudb"]
