FROM rust:1-bookworm AS build
WORKDIR /build
COPY . .
RUN cargo build --locked --release -p abyss-server

FROM debian:bookworm-slim
RUN useradd --system --uid 10001 --create-home --user-group abyss \
    && mkdir -p /app/data \
    && chown abyss:abyss /app/data \
    && chmod 0700 /app/data
WORKDIR /app
COPY --from=build /build/target/release/abyss-server /usr/local/bin/abyss-server
USER abyss
ENV BIND_ADDR=0.0.0.0:8787
ENV RATING_FILE=/app/data/ratings.json
EXPOSE 8787
ENTRYPOINT ["/usr/local/bin/abyss-server"]
