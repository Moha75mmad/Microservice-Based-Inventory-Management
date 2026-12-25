# Microservice-Based Inventory Management

**English** | [فارسی](README.fa.md)

An inventory management and analysis system for smart warehouses, built as microservices. It tracks products, orders and stock movements, warns when stock runs low, and shows everything in a live web dashboard. The backend is Python (FastAPI), the frontend is React, and the whole system runs on Kubernetes.

It is the implementation behind the paper *A Microservice-Based Inventory Management and Analysis System for Smart Warehouses*.

![The Overview page: record counts, low-stock alerts and a chart of the records in the system](docs/overview.png)

## Features

- **Live dashboard:** counts, charts and tables update on their own when data changes.
- **Inventory, orders and transactions:** searchable, sortable tables that stay fast with hundreds of thousands of rows.
- **Low-stock alerts:** a separate service watches stock levels and reports a product within about a second of it running low.
- **Stock report:** stock value and shortages by category, with a Matplotlib chart.
- **Data import:** the Online Retail dataset with one click, or your own CSV and Excel files. Broken, invalid and repeated rows are left out.
- **Customer feedback stream:** reviews appear one by one, like a live feed.
- **Fault tolerance:** several replicas of every service, replicated databases with automatic failover, and automatic scaling under load.
- **Ready for IoT scanners:** the API endpoint exists; no device is connected yet.

## Architecture

The browser only talks to the API gateway. The gateway sends each request to the service that owns it, and no other backend service can be reached from outside the cluster.

```mermaid
flowchart TB
    UI["warehouse-ui (React)"] --> GW["api-gateway (nginx)"]
    GW --> INV[inventory-service]
    GW --> ORD[order-service]
    GW --> TRX[transaction-service]
    GW --> ALR[alert-service]
    GW --> DSH[dashboard-service]
    GW --> STR[stream-service]
    GW --> COL[load-online-retail-service]
    INV --> PG[("PostgreSQL<br/>3 instances")]
    ORD --> PG
    TRX --> PG
    ALR --> MG[("MongoDB<br/>3 members")]
    STR --> MG
    COL --> MG
```

### Services

| Service | Responsibility | Gateway routes | Cluster port |
|---|---|---|---|
| inventory-service | Products, stock levels and the stock report | `/inventory/add`, `/inventory/analyze`, `/inventory/low-stock`, `/inventory/report`, `/inventory/report/chart.png` | 8000 |
| order-service | Orders | `/orders`, `/orders/place` | 8001 |
| load-online-retail-service | Data collection: imports, file uploads, IoT scans, customer reviews | `/inventory/load-online-retail`, `/inventory/upload`, `/inventory/scan`, `/clear-all-data` | 8002 |
| dashboard-service | Totals, collected from the other services | `/dashboard` | 8003 |
| stream-service | Plays back the customer reviews | `/stream_data` | 8004 |
| transaction-service | The log of every stock movement | `/transactions`, `/transactions/add`, `/transactions/summary` | 8005 |
| alert-service | Watches stock and records low-stock alerts | `/alerts`, `/alerts/events` | 8006 |

### Data ownership

Each service that stores data has its own database and database user. Services reach each other's data only through HTTP APIs.

| Service | Database | Data |
|---|---|---|
| inventory-service | PostgreSQL, `inventory` | Products and stock changes |
| order-service | PostgreSQL, `orders` | Orders |
| transaction-service | PostgreSQL, `transactions` | Transactions |
| alert-service | MongoDB, `alerts` | Alert events |
| load-online-retail-service | MongoDB, `collector` | Reviews, IoT scans and the state of imports |
| stream-service | MongoDB, `stream` | Current position in the review stream |

### Consistency between services

Only inventory-service changes stock. The other services ask it to, through `/internal/...` routes that the gateway does not expose. When a connection breaks halfway:

- Every stock change has a unique reference, so repeating a request never applies it twice.
- An order whose outcome is unknown is cancelled, and its stock is returned.
- If transaction-service is down, inventory-service keeps the transactions and delivers them later.
- A bulk import is either saved completely or rolled back completely.

An order's transaction normally shows up in the transactions list a fraction of a second after the order itself.

## Getting started

The system was built and tested on Docker Desktop for Windows. You need:

- Docker Desktop with Kubernetes turned on, using the **kind** cluster type
- About 8 GB of memory available to Docker
- `kubectl` and Python 3 (the scripts need no extra packages)

Run all commands from the root folder of the repository. They are the same in PowerShell on Windows and in a terminal on Linux and macOS, unless a separate version is given. If your system has no `python` command, which is common on Linux and macOS, use `python3` instead.

### 1. Build the images

```
python tools/images.py
```

This starts a local registry, connects the Kubernetes node to it, then builds and pushes every image. Run it again if you reset the Kubernetes cluster.

### 2. Deploy the databases

PostgreSQL is managed by the CloudNativePG operator, so install that first:

```
kubectl apply --server-side -f https://github.com/cloudnative-pg/cloudnative-pg/releases/download/v1.31.0/cnpg-1.31.0.yaml
kubectl rollout status deployment/cnpg-controller-manager -n cnpg-system
kubectl apply -f deployment-postgres.yaml
kubectl apply -f deployment-mongo.yaml
kubectl wait --for=condition=Ready cluster/warehouse-db --timeout=300s
kubectl wait --for=condition=complete job/mongo-setup --timeout=300s
```

### 3. Deploy the services

```
kubectl apply -R -f backend
kubectl apply -f frontend/deployment-ui.yaml
```

The services create their own tables when they start.

### 4. Turn on automatic scaling (optional)

```
kubectl apply -f metrics-server.yaml
kubectl apply -f autoscaling.yaml
```

### 5. Open the site

| Address | What it is |
|---|---|
| http://localhost | Web interface |
| http://localhost:8000 | API gateway |

Check that every pod is running:

```
kubectl get pods
```

## Loading data

A new installation is empty. There are three ways to fill it:

**Online Retail dataset.** On the **Data tools** page, choose the Online Retail import. It downloads the public [UCI dataset](https://archive.ics.uci.edu/dataset/352/online+retail) of 541,909 sales rows, drops repeated rows, returns and invalid rows, and creates one product per stock code. The result is 3,829 products, 4,339 orders and 530,391 transactions.

**Your own file.** Upload a `.csv` or `.xlsx` file of up to 20 MB on the same page. It needs columns for the product code, name, quantity and price; category is optional. Common names such as `sku`, `description` or `unit_price` are recognised.

**Synthetic data.** This script generates a simulated year of stock movements and loads it into an empty system:

```
python tools/seed_dataset.py --products 5000 --transactions 500000
```

> [!WARNING]
> **Clear all data** on the Data tools page permanently deletes all products, orders and transactions.

## API

All public routes are available at `http://localhost:8000`. For example, to add a product:

```http
POST /inventory/add
Content-Type: application/json

{"product_code": "BOX-1", "name": "Carton box", "category": "Packing", "quantity": 20, "price": 1.5}
```

And to order it:

```http
POST /orders/place
Content-Type: application/json

{"customer_name": "Northgate Supplies", "product_code": "BOX-1", "quantity": 2}
```

The lists (`/inventory/analyze`, `/inventory/low-stock`, `/orders`, `/transactions` and `/alerts`) are paged and return a `total`. They accept these query parameters:

| Parameter | Meaning | Default |
|---|---|---|
| `limit` | Rows per page, 1 to 500 | 50 |
| `offset` | Rows to skip | 0 |
| `search` | Text to look for | none |
| `sort` | Column to sort by | `id` |
| `desc` | `true` for descending order | `false` |

### Swagger documentation

Each Python service has its own Swagger page, reachable through a port forward. For order-service:

```
kubectl port-forward service/order-service 9001:8001
```

Then open http://localhost:9001/docs.

### Connecting an IoT scanner

A device reports each scan with a request like this:

```http
POST /inventory/scan
Content-Type: application/json

{"device_id": "gate-1", "product_code": "BOX-1", "change": -1, "scan_id": "000123"}
```

A positive `change` means goods coming in, a negative one goods going out. `scan_id` is optional and stops a repeated request from being counted twice.

## Configuration

These environment variables can be set in the service's manifest:

| Variable | Service | Meaning | Default |
|---|---|---|---|
| `ALERT_THRESHOLD` | alert-service | Alert when stock is below this number | 5 |
| `CHECK_INTERVAL_SECONDS` | alert-service | Time between stock checks | 0.5 |
| `LOW_STOCK_THRESHOLD` | inventory-service | Stock counted as low in the report | 10 |
| `RETAIL_URL` | load-online-retail-service | Address of the Online Retail file | UCI archive |
| `REVIEWS_URL` | load-online-retail-service | Address of the customer reviews file | Google Drive file |

Database users and passwords are in the Secrets in `deployment-postgres.yaml` and `deployment-mongo.yaml`.

> [!IMPORTANT]
> The manifests are meant for a local cluster. Before using them anywhere else, change the database passwords and remove `--kubelet-insecure-tls` from `metrics-server.yaml`. The API has no login, so do not expose it to the internet as it is.

## Scaling and availability

- **Services:** every service runs three replicas with CPU and memory limits. With `autoscaling.yaml`, seven of them grow to as many as six replicas when CPU use rises, and shrink again a few minutes after the load drops. The web interface and load-online-retail-service stay at three. To watch it happen: `kubectl get hpa --watch`.
- **PostgreSQL:** three instances. A write is confirmed only after a second instance has received it.
- **MongoDB:** a replica set of three members.

When a primary database instance fails, another takes over automatically. Docker Desktop runs a single node by default, though, and if that node goes down, everything on it stops.

## Tests

### Backend

The tests run the real service images against separate, temporary databases, so your data is not touched. Build the images first (step 1 above).

```
docker compose -f tests/docker-compose.yml run --rm --build tests
docker compose -f tests/docker-compose.yml down
```

To run only the tests that need no services, which takes a few seconds:

```
docker compose -f tests/docker-compose.yml run --rm --build --no-deps unit
```

### Frontend

```
docker build --target test -t warehouse-ui-tests frontend
docker run --rm warehouse-ui-tests
```

### Database failover

These tests run against the deployed system. They kill the primary database under load, then check that the system recovers; the PostgreSQL test also checks that no confirmed order is lost. Expect errors on the site for a few seconds.

```
python tests/failover.py postgres
python tests/failover.py mongo
```

## Load testing with Apache JMeter

The test simulates 100 users for one hour. Each user sends one transaction every 0.67 seconds, which adds up to about 540,000 transactions. Half of them are orders and half are stock transactions.

**Windows (PowerShell)**

```powershell
docker build -t warehouse-jmeter loadtest
mkdir loadtest/results/my-run
docker run --rm --add-host host.docker.internal:host-gateway -v "${PWD}/loadtest/results/my-run:/out" warehouse-jmeter -l /out/results.jtl -j /out/jmeter.log -e -o /out/report "-Jusers=100" "-Jinterval=0.6667" "-Jduration=3600" "-Jrun=my-run"
python loadtest/summary.py loadtest/results/my-run
```

**Linux and macOS**

```bash
docker build -t warehouse-jmeter loadtest
mkdir -p loadtest/results/my-run
docker run --rm --add-host host.docker.internal:host-gateway -v "${PWD}/loadtest/results/my-run:/out" warehouse-jmeter -l /out/results.jtl -j /out/jmeter.log -e -o /out/report "-Jusers=100" "-Jinterval=0.6667" "-Jduration=3600" "-Jrun=my-run"
python3 loadtest/summary.py loadtest/results/my-run
```

The full report is in `loadtest/results/my-run/report/index.html`. To change the load, use `-Jusers`, `-Jinterval` (seconds between two transactions of one user), `-Jduration` and `-Jramp` (both in seconds), and `-Jproducts`. Before another run, use a new folder name, because JMeter does not write over an existing report.

The load test writes to the live databases. All its product codes start with `JMT-`; to remove them afterwards:

```
python tools/remove_test_rows.py JMT-
```

### Measured results

The full one-hour run and two short runs, on a single Docker Desktop node with 7.6 GB of memory and about 500,000 transactions already stored:

| Load | Duration | Transactions | Throughput | Average response | 95th percentile | Errors |
|---|---|---|---|---|---|---|
| 100 users, one transaction every 0.67 s each | 1 hour | 539,041 | 150 per second | 33 ms | 57 ms | 0 |
| 1,000 users at the same time, one transaction every 6.67 s each | 75 seconds | 10,706 | 142 per second | 25 ms | 45 ms | 0 |
| 50 users without pauses | 45 seconds | 16,437 | 364 per second | 134 ms | 261 ms | 0 |

In the one-hour run, 99% of the requests finished within about 89 ms and the slowest took 522 ms. Afterwards the stock of all 200 test products matched their transactions exactly, and every one of the 269,546 confirmed orders was in the transaction log.

The summary of that run is in [`summary.txt`](loadtest/results/one-hour/summary.txt). The JMeter report with its charts is in `loadtest/results/one-hour/report`; open its `index.html` in a browser after cloning, because GitHub shows only its source.

In the run with 1,000 simultaneous users, the slowest response took 418 ms and low-stock alerts arrived within 0.55 seconds.

In the PostgreSQL failover test, new orders were refused for about 16 seconds and none of the 2,405 confirmed orders was lost.

## Common commands

Deploy a change to one service (use the folder name for the image and the service name for the deployment):

```
python tools/images.py order_service
kubectl rollout restart deployment order-service
```

Follow the logs of a service:

```
kubectl logs -f deployment/order-service
```

Remove a service from the cluster:

```
kubectl delete -f backend/order_service/order-service.yaml
```

## Project structure

| Path | Contents |
|---|---|
| `backend/` | One folder per service, with its code, Dockerfile and Kubernetes manifest |
| `frontend/` | The React application |
| `deployment-postgres.yaml`, `deployment-mongo.yaml` | Database clusters, users and passwords |
| `autoscaling.yaml`, `metrics-server.yaml` | Automatic scaling |
| `tools/` | Scripts for building images, generating data and removing test rows |
| `tests/` | Backend tests and the failover test |
| `loadtest/` | JMeter plan and the script that summarises its results |
