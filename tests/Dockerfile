FROM python:3.9-slim
WORKDIR /tests
RUN pip install pytest httpx pandas openpyxl matplotlib pymongo pyyaml psycopg2-binary
CMD ["pytest", "-q", "-p", "no:cacheprovider"]
