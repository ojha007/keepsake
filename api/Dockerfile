# Keepsake search Lambda image: web API + indexer (same image, different handler).
FROM public.ecr.aws/lambda/python:3.12

# boto3 pinned so S3 Vectors APIs exist; fastembed + text model for turning searches into vectors
RUN pip install --no-cache-dir "boto3==1.43.114" "fastembed==0.9.1" "onnxruntime==1.31.1" "cryptography==50.0.2" -t "${LAMBDA_TASK_ROOT}"

ENV MODELS_DIR=/opt/models EMBED_MODEL=jinaai/jina-clip-v1
COPY fetch_models.py /tmp/fetch_models.py
RUN PYTHONPATH="${LAMBDA_TASK_ROOT}" python /tmp/fetch_models.py text && rm /tmp/fetch_models.py
ENV HF_HUB_OFFLINE=1

COPY app/ ${LAMBDA_TASK_ROOT}/
# Lambda runs the code as a non-root user: make sure it can read it whatever the files' permissions were locally
RUN chmod -R a+rX "${LAMBDA_TASK_ROOT}"

CMD ["api.handler"]
