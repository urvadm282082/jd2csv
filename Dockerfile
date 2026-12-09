FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && python -m spacy download en_core_web_sm

# keep the learned model on a volume so it survives container restarts
ENV JD2CSV_MODEL_DIR=/model
VOLUME ["/model", "/data"]

ENTRYPOINT ["jd2csv"]
CMD ["--help"]
# usage: docker run --rm -v "$PWD:/data" -v jd2csv-model:/model jd2csv convert /data/jds -o /data/jobs.csv
