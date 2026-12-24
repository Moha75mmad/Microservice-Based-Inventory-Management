# Base Python image
FROM python:3.9-slim

# Working directory
WORKDIR /app

# Install the dependencies (before copying the code, so a code change does not download them again)
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copy the service files
COPY dashboard_service.py ./

# Start the microservice
CMD ["uvicorn", "dashboard_service:app", "--host", "0.0.0.0", "--port", "5004"]
