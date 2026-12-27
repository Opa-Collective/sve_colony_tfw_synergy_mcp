FROM rust:1.99-bookworm AS builder
WORKDIR /src
COPY . .
RUN cargo build --locked --release -p colony-api -p colony-worker -p colonyctl

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY --from=builder /src/target/release/colony-api /usr/local/bin/
COPY --from=builder /src/target/release/colony-worker /usr/local/bin/
COPY --from=builder /src/target/release/colonyctl /usr/local/bin/
COPY ui /opt/colony/ui
COPY db /opt/colony/db
WORKDIR /opt/colony
CMD ["colony-api"]
