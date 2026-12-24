# Base Python image
FROM python:3.9-slim

# Working directory
WORKDIR /app

# Install the dependencies (before copying the code, so a code change does not download them again)
COPY requirements.txt .
RUN pip install -r requirements.txt
# Build the matplotlib font cache, so the service starts quickly
ENV MPLCONFIGDIR=/app/.matplotlib
RUN python -c "import matplotlib.font_manager"

# Copy the service files
COPY inventory_service.py stock.py relay.py database.py models.py paging.py report.py internal_api.py ./

# Start the microservice
CMD ["uvicorn", "inventory_service:app", "--host", "0.0.0.0", "--port", "5001"]
