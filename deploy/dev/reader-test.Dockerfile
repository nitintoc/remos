# Tests of the document reader inside its own image (Docling and the models), plus pytest.
FROM remfoundry-doc-reader:dev
USER root
RUN pip install --no-cache-dir pytest==9.2.0 ruff==0.17.8
USER 65534:65534
