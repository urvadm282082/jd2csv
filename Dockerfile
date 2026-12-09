FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY app ./app
COPY .streamlit ./.streamlit
RUN pip install --no-cache-dir ".[app]" && python -m spacy download en_core_web_sm

# keep the learned model on a volume so it survives container restarts
ENV JD2CSV_MODEL_DIR=/model
VOLUME ["/model", "/data"]
EXPOSE 8501

ENTRYPOINT ["jd2csv"]
CMD ["--help"]
# CLI:     docker run --rm -v "$PWD:/data" -v jd2csv-model:/model jd2csv convert /data/jds -o /data/jobs.csv
# Web app: docker run --rm -p 8501:8501 -v jd2csv-model:/model --entrypoint streamlit jd2csv \
#              run app/streamlit_app.py --server.address 0.0.0.0
