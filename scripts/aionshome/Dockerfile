FROM alpine:3.22 AS upstream
RUN apk add --no-cache git ca-certificates
WORKDIR /upstream
ARG AIONS_COMMIT=e1662988a47a4973485452ddf9c2815db843517f
RUN git init && git remote add origin https://github.com/death34018-hue/AionsHome.git \
 && git fetch --depth 1 --filter=blob:none origin "$AIONS_COMMIT" \
 && git sparse-checkout set --no-cone /LICENSE /aion-chat/ /public/ /AionPet/ /AionsHome-Visitor-Lounge/ /Connor-Codex/ /Connor-BrowserTool/ /vendor/pyncm-1.8.1-py3-none-any.whl \
 && git checkout --detach FETCH_HEAD && test "$(git rev-parse HEAD)" = "$AIONS_COMMIT" \
 && rm -rf .git

FROM python:3.12-slim-bookworm
COPY --from=node:24-bookworm-slim /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates ffmpeg libportaudio2 libstdc++6 libatomic1 tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --home-dir /home/aion --create-home --uid 10001 aion
COPY --from=upstream /upstream/aion-chat/requirements.txt /tmp/aions-requirements.txt
COPY --from=upstream /upstream/vendor/pyncm-1.8.1-py3-none-any.whl /tmp/wheels/
RUN sed -e '/^pywin32$/d' -e 's/^opencv-python$/opencv-python-headless/' \
    -e 's/^mcp$/mcp==1.27.0/' /tmp/aions-requirements.txt >/tmp/aions-linux.txt \
 && pip install --no-cache-dir --find-links /tmp/wheels -r /tmp/aions-linux.txt \
 && rm -rf /tmp/wheels /tmp/aions-linux.txt /tmp/aions-requirements.txt
COPY --from=upstream --chown=aion:aion /upstream/ /opt/aionshome/
COPY scripts/aionshome/gateway.py scripts/aionshome/export_snapshot.py backend/emoi_aionshome.py /opt/emoi-bridge/
RUN mkdir -p /opt/aionshome/Connor-Codex/uploads /opt/aionshome/public/wallpaper \
 && chown -R aion:aion /opt/aionshome/Connor-Codex/uploads /opt/aionshome/public/wallpaper
COPY scripts/aionshome/fuse_pages.py /opt/emoi-bridge/
COPY scripts/aionshome/fused.css scripts/aionshome/fused.js /opt/aionshome/aion-chat/static/
COPY web/assets/emoi-white-lilies.webp /opt/aionshome/aion-chat/static/emoi-lilies.webp
RUN python /opt/emoi-bridge/fuse_pages.py /opt/aionshome/aion-chat/static
ENV HOME=/home/aion PYTHONPATH=/opt/emoi-bridge:/opt/aionshome/aion-chat PYTHONUNBUFFERED=1 TZ=Asia/Shanghai
USER aion
WORKDIR /opt/aionshome/aion-chat
CMD ["python", "-m", "uvicorn", "gateway:create", "--factory", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers", "--no-access-log"]
