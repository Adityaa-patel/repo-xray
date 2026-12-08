FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY xray ./xray
RUN pip install --no-cache-dir .

WORKDIR /src
RUN mkdir -p /out && chown 1000:1000 /out
VOLUME ["/src", "/out"]
USER 1000:1000
ENTRYPOINT ["xray"]
CMD ["/src", "--out", "/out/xray-report.html"]
