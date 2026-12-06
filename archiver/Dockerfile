# Keepsake archiver: iCloud Photos -> S3, previews, and on-device photo analysis (scenes + faces)
# Built for linux/arm64 (Fargate Graviton, cheaper) by default; also builds on amd64.
FROM python:3.12-slim

ARG TARGETARCH
ARG ICLOUDPD_VERSION=1.32.3
ARG RC_RELEASE=v1.75.2

# upgrade: OS security fixes released since the base image was built (ECR's scan flagged glibc, krb5, libxml2, libtiff)
RUN apt-get update \
 && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends ca-certificates curl unzip tini ffmpeg libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*

# rclone (pinned). The build arg must NOT start with RCLONE_: rclone treats RCLONE_* env vars as its own flags.
RUN set -eux; \
    arch="${TARGETARCH:-$(dpkg --print-architecture)}"; \
    curl -fsSL -o /tmp/rclone.zip \
      "https://github.com/rclone/rclone/releases/download/${RC_RELEASE}/rclone-${RC_RELEASE}-linux-${arch}.zip"; \
    unzip -q /tmp/rclone.zip -d /tmp; \
    install -m 0755 /tmp/rclone-*/rclone /usr/local/bin/rclone; \
    rm -rf /tmp/rclone*; \
    rclone version

# pyicloud (pinned): the archiver talks to iCloud Photos through it (asset IDs, downloads, delete by ID)
ARG PYICLOUD_VERSION=2026.10.1
RUN pip install --no-cache-dir "pyicloud==${PYICLOUD_VERSION}" && python -c "import pyicloud"

# icloudpd (pinned): kept for one release as a fallback (ARCHIVER_ENGINE=icloudpd)
RUN pip install --no-cache-dir "icloudpd==${ICLOUDPD_VERSION}" && icloudpd --version

# preview generation (HEIC support via pillow-heif wheels) + open-source models (ONNX, CPU)
RUN pip install --no-cache-dir "boto3==1.43.114" "pillow==12.3.0" "pillow-heif==1.8.1" \
      "onnxruntime==1.31.1" "fastembed==0.9.1" "insightface==2.1"

# Bake model weights into the image (scene: jina-clip-v1, faces: InsightFace buffalo_l)
ENV MODELS_DIR=/opt/models EMBED_MODEL=jinaai/jina-clip-v1
COPY fetch_models.py /tmp/fetch_models.py
# readable by the archiver user (the Hugging Face cache writes some files owner-only, which logged warnings)
RUN python /tmp/fetch_models.py image faces && rm /tmp/fetch_models.py && chmod -R a+rX /opt/models
ENV HF_HUB_OFFLINE=1

RUN useradd --create-home --uid 1000 archiver
# our code in a folder of its own: /usr/local/bin already has pip's command-line tools (pyicloud's is called "icloud")
COPY --chmod=0755 archive.py ledger.py archive.sh make_previews.py analyze.py state.py staging.py /opt/keepsake/
COPY archiving /opt/keepsake/archiving
COPY icloud /opt/keepsake/icloud
COPY previewing /opt/keepsake/previewing
# the archiver user must be able to read the code whatever the files' permissions were on the computer that built it
RUN chmod -R a+rX /opt/keepsake
ENV PATH=/opt/keepsake:$PATH

USER archiver
WORKDIR /home/archiver
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "/opt/keepsake/archive.py"]
