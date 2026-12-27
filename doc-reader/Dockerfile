# The document reader service (SPEC 10.1, decision 0014). Docling on CPU with its models inside
# the image, so it reads offline. Gets file bytes from the API over an internal network; has no
# file volume, no database and no internet (compose.yaml).
FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
# PyTorch for CPU comes from its own index, pinned; everything else from PyPI, pinned by the
# versions checked in step 7 (constraints.txt is `pip freeze` of the checked image).
COPY constraints.txt /opt/rf/constraints.txt
RUN pip install --no-cache-dir torch==2.16.0+cpu torchvision==0.29.2+cpu \
      --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -c /opt/rf/constraints.txt docling==2.159.2 onnxruntime==1.32.0
# Only the three models step 7 needs: page layout, tables, scan reading (ONNX). The dictionary
# for scan reading comes with the PyTorch download, whose model files are then removed, as is
# the ONNX copy of the layout model that `layout` also fetches.
# Downloads from Hugging Face can drop on some networks: each is tried up to five times. The
# sha256 check below still decides whether the files are the right ones.
COPY models.sha256 /opt/rf/models.sha256
RUN get() { for attempt in 1 2 3 4 5; do "$@" && return 0; \
      echo "Model download failed (attempt $attempt), retrying..." >&2; sleep 15; done; return 1; } \
 && get docling-tools models download layout tableformer -o /models \
 && get docling-tools models download rapidocr --rapidocr-backend-lang onnxruntime:ch -o /models \
 && get docling-tools models download rapidocr --rapidocr-backend-lang torch:ch -o /models \
 && rm -rf /models/RapidOcr/*.pth /models/*/.cache /models/docling-project--docling-layout-heron-onnx \
 && cd /models && sha256sum --check --strict --quiet /opt/rf/models.sha256 \
 && { [ "$(find /models -type f | wc -l)" = "$(wc -l < /opt/rf/models.sha256)" ] \
      || { echo "Model files differ from models.sha256:" >&2; find /models -type f | sort >&2; exit 1; }; } \
 && chmod -R a=rX /models
COPY doc_reader /usr/local/lib/python3.12/site-packages/doc_reader
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    DOCLING_ARTIFACTS_PATH=/models HOME=/tmp
USER 65534:65534
ENTRYPOINT ["python", "-I", "-m", "doc_reader"]
