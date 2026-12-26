# The box every user script runs in (SPEC 9.5). Fixed and bundled: plain Python with its
# standard library only; nothing can be installed at run time. The sandbox runner starts it
# with gVisor, no network, a read-only file system and a non-root user.
FROM python:3.12-slim-trixie
RUN rm -rf /usr/local/lib/python3.12/site-packages/pip* /usr/local/bin/pip* \
    && rm -rf /usr/local/lib/python3.12/ensurepip /var/lib/apt/lists/*
COPY wrapper.py /opt/rf/wrapper.py
USER 65534:65534
WORKDIR /tmp
ENTRYPOINT ["python", "-I", "-S", "-B", "/opt/rf/wrapper.py"]
