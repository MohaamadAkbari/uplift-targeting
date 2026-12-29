# One image for the what-if API and the batch job (Phase 8). It holds no customer data and no model: they are mounted.
# To update the base: docker buildx imagetools inspect python:3.13-slim
FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

# LightGBM needs OpenMP, which slim images leave out
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app

COPY requirements-serve.txt ./
RUN pip install --no-cache-dir -r requirements-serve.txt

# Installed with -e, because the package finds configs/ and reports/ next to its source folder
COPY pyproject.toml README.md LICENSE ./
COPY src src
COPY configs configs
COPY scripts/campaign.py scripts/
COPY reports/decision_policy.json reports/evaluation.json reports/
# COPY keeps each file's permissions, so a file that only its owner can read must be opened to the image's user
RUN pip install --no-cache-dir --no-deps -e . && mkdir -p data models outputs && chown 1000:1000 outputs \
    && chmod -R a+rX /app

# There is no git in the image, so the commit is written in when it is built
ARG COMMIT=unknown
ENV UPLIFT_COMMIT=$COMMIT

USER 1000:1000
EXPOSE 8000
CMD ["uvicorn", "--factory", "uplift_targeting.serve.api:create_app", "--host", "0.0.0.0", "--port", "8000"]
