FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY xray ./xray
RUN pip install --no-cache-dir .

WORKDIR /src
VOLUME ["/src", "/out"]
ENTRYPOINT ["xray"]
CMD ["/src", "--out", "/out/xray-report.html"]
