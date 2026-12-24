"""Unit tests: dataset generator, load test files and Kubernetes manifests (no services needed)."""
import csv
import importlib.util
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pytest
import yaml

REPO = Path("/repo")


@pytest.fixture
def seed(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(REPO / "tools"))
    spec = importlib.util.spec_from_file_location("seed_dataset", REPO / "tools/seed_dataset.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "OUT", tmp_path / "data")
    return module


# ---------- tools/seed_dataset.py
def test_generated_dataset_is_consistent(seed):
    products, orders, transactions = seed.simulate(200, 5000, 365, 42)
    assert len(products) == 200 and abs(len(transactions) - 5000) <= 10
    level = Counter()
    for code, change, _, _ in transactions:
        level[code] += change
        assert level[code] >= 0
    assert all(level[p["code"]] == p["stock"] for p in products)
    assert Counter((c, -q) for _, c, q, _ in orders) == Counter((c, n) for c, n, kind, _ in transactions if kind == "Add Order")
    assert {s for *_, s in orders} <= {"Pending", "Shipped", "Delivered"}
    assert sum(p["stock"] < 5 for p in products) >= 200 // 25


def test_same_seed_gives_the_same_data(seed):
    names = lambda s: [(p["code"], p["name"], p["price"], p["stock"]) for p in seed.simulate(50, 500, 30, s)[0]]
    assert names(1) == names(1) != names(2)


def run_seed(seed, monkeypatch, *args, rows="0"):
    calls = []

    def psql(database, *a, stdin=None):
        calls.append((a, stdin.read().count(b"\n") if stdin else None))
        return rows if stdin is None else "COPY"
    monkeypatch.setattr(seed, "psql", psql)
    monkeypatch.setattr(sys, "argv", ["seed_dataset.py", *args])
    seed.main()
    return calls


def test_seed_only_writes_files(seed, monkeypatch):
    assert run_seed(seed, monkeypatch, "--products", "20", "--transactions", "200", "--no-load") == []
    with (seed.OUT / "inventory.csv").open(encoding="utf-8") as f:
        assert len(list(csv.reader(f))) == 20
    assert (seed.OUT / ".gitignore").read_text() == "*\n"


def test_seed_loads_all_three_tables(seed, monkeypatch):
    calls = run_seed(seed, monkeypatch, "--products", "20", "--transactions", "200")
    assert [re.search(r"COPY (\w+)", a[1]).group(1) for a, n in calls if n] == ["inventory", "orders", "transactions"]
    assert next(n for a, n in calls if n) == 20


def test_seed_refuses_a_filled_database_and_bad_sizes(seed, monkeypatch):
    with pytest.raises(SystemExit, match="already hold 21"):
        run_seed(seed, monkeypatch, rows="7")
    with pytest.raises(SystemExit, match="at least"):
        run_seed(seed, monkeypatch, "--products", "10", "--transactions", "5")
    assert not seed.OUT.exists()


# ---------- loadtest
def test_jmeter_summary(tmp_path):
    lines = ["timeStamp,elapsed,label,responseCode,success", "1000,5,Setup: add product,200,true"]
    lines += [f"{1000 + i * 100},{10 + i},Place order,200,true" for i in range(99)] + ["10900,100,Place order,503,false"]
    (tmp_path / "results.jtl").write_text("\n".join(lines))
    out = subprocess.run([sys.executable, REPO / "loadtest/summary.py", tmp_path], capture_output=True, text=True).stdout
    assert "100 transactions in 10 s (10.0/s, 36,000 per hour)" in out
    assert "(5xx): 1, all failures: 1" in out and "max 108 ms" in out


def test_jmeter_plan_defaults_give_540000_transactions_per_hour():
    root = ET.parse(REPO / "loadtest/warehouse.jmx").getroot()
    text = ET.tostring(root, encoding="unicode")
    for default in ("${__P(users,100)}", "${__P(interval,0.6667)}", "${__P(duration,3600)}"):
        assert default in text
    paths = [e.text for e in root.iter("stringProp") if e.get("name") == "HTTPSampler.path"]
    assert paths == ["/inventory/add", "/orders/place", "/transactions/add"]


# ---------- manifests
def documents(path):
    return [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]


MANIFESTS = sorted((REPO / "backend").glob("*/*.yaml")) + [REPO / "frontend/deployment-ui.yaml"]


@pytest.mark.parametrize("path", MANIFESTS, ids=lambda p: p.stem)
def test_service_manifest(path):
    deployment, service = documents(path)
    pod = deployment["spec"]["template"]
    container = pod["spec"]["containers"][0]
    assert deployment["spec"]["replicas"] == 3
    assert set(container["resources"]["limits"]) == {"cpu", "memory"} and "readinessProbe" in container
    assert deployment["spec"]["selector"]["matchLabels"] == pod["metadata"]["labels"] == service["spec"]["selector"]
    assert service["spec"]["ports"][0]["targetPort"] == container["ports"][0]["containerPort"]
    public = service["metadata"]["name"] in ("api-gateway", "warehouse-ui-service")
    assert service["spec"]["type"] == ("LoadBalancer" if public else "ClusterIP")
    if path.parent.name.endswith("_service"):
        assert f'"{container["ports"][0]["containerPort"]}"' in (path.parent / "Dockerfile").read_text(encoding="utf-8")


def test_gateway_routes_use_real_services_and_ports():
    real = {(s["metadata"]["name"], s["spec"]["ports"][0]["port"]) for p in MANIFESTS for s in documents(p) if s["kind"] == "Service"}
    config = (REPO / "backend/api_gateway/default.conf.template").read_text(encoding="utf-8")
    routes = {(n, int(p)) for n, p in re.findall(r"\s([a-z-]+-service):(\d+);", config)}
    assert len(routes) == 7 and routes <= real


def test_autoscaling_targets_exist():
    deployments = {d["metadata"]["name"] for p in MANIFESTS for d in documents(p) if d["kind"] == "Deployment"}
    scalers = documents(REPO / "autoscaling.yaml")
    assert len(scalers) == 7
    for s in scalers:
        assert s["spec"]["scaleTargetRef"]["name"] in deployments
        assert (s["spec"]["minReplicas"], s["spec"]["maxReplicas"]) == (3, 6)


def pod_specs(kind):
    return [d["spec"]["template"]["spec"] for p in MANIFESTS for d in documents(p) if d["kind"] == kind]


def test_postgres_has_three_instances_and_keeps_every_commit():
    found = documents(REPO / "deployment-postgres.yaml")
    cluster = next(d["spec"] for d in found if d["kind"] == "Cluster")
    assert cluster["instances"] == 3 and cluster["postgresql"]["synchronous"] == {"method": "any", "number": 1}
    owners = {cluster["bootstrap"]["initdb"]["database"]: cluster["bootstrap"]["initdb"]["owner"]}
    owners.update({d["spec"]["name"]: d["spec"]["owner"] for d in found if d["kind"] == "Database"})
    assert owners == {"inventory": "inventory", "orders": "orders", "transactions": "transactions"}


def test_mongo_is_a_replica_set_of_three():
    found = documents(REPO / "deployment-mongo.yaml")
    mongo = next(d["spec"] for d in found if d["kind"] == "StatefulSet")
    assert mongo["replicas"] == 3 and mongo["volumeClaimTemplates"]
    assert "--replSet rs0" in mongo["template"]["spec"]["containers"][0]["command"][2]
    uris = [d["stringData"]["uri"] for d in found if d["kind"] == "Secret" and "uri" in d["stringData"]]
    assert len(uris) == 3 and all(uri.count(".mongo:27017") == 3 and "replicaSet=rs0" in uri for uri in uris)


def test_no_two_services_share_a_database():
    secrets = {d["metadata"]["name"]: d["stringData"].get("uri") for f in ("deployment-postgres.yaml", "deployment-mongo.yaml")
               for d in documents(REPO / f) if d["kind"] == "Secret"}
    used = [e["valueFrom"]["secretKeyRef"]["name"] for spec in pod_specs("Deployment") for e in spec["containers"][0].get("env", [])
            if e["name"] in ("DATABASE_URL", "MONGO_URL")]
    assert len(used) == 6 == len(set(used)) and all(secrets[name] for name in used)
    assert len({secrets[name] for name in used}) == 6


@pytest.mark.parametrize("service,tables", [("inventory_service", {"inventory", "stock_movements"}), ("order_service", {"orders", "order_requests"}),
                                            ("transaction_service", {"transactions"})])
def test_models_only_describe_the_services_own_tables(service, tables):
    text = (REPO / "backend" / service / "models.py").read_text(encoding="utf-8")
    assert set(re.findall(r'__tablename__ = "(\w+)"', text)) == tables


def test_docker_images_contain_every_local_module():
    for folder in (REPO / "backend").glob("*_service"):
        modules = {p.name for p in folder.glob("*.py")}
        copied = set(re.findall(r"[\w-]+\.py", " ".join(re.findall(r"^COPY .*", (folder / "Dockerfile").read_text(encoding="utf-8"), re.M))))
        assert modules == copied, folder.name


def test_images_come_from_the_local_registry():
    images = [spec["containers"][0]["image"] for spec in pod_specs("Deployment")]
    ports = {re.fullmatch(r"localhost:(\d+)/[a-z-]+(?::latest)?", image).group(1) for image in images}
    assert ports == {str(p) for p in range(5001, 5010)}
    assert all(spec["containers"][0].get("imagePullPolicy", "Always") == "Always" for spec in pod_specs("Deployment"))


@pytest.mark.parametrize("name,copies", [("database.py", 3), ("paging.py", 3), ("mongo.py", 3), ("internal_api.py", 6)])
def test_shared_files_are_identical_in_every_service(name, copies):
    found = list((REPO / "backend").glob(f"*/{name}"))
    assert len(found) == copies and len({sha256(p.read_bytes()).hexdigest() for p in found}) == 1


# ---------- tools/remove_test_rows.py
def test_removing_test_rows(monkeypatch):
    sys.path.insert(0, str(REPO / "tools"))
    import remove_test_rows as tool
    calls = []
    monkeypatch.setattr(tool, "psql", lambda database, *a: calls.append((database, a[1])) or "DELETE 0")
    monkeypatch.setattr(sys, "argv", ["x", "JMT-"])
    tool.main()
    assert len(calls) == 4 and all("LIKE 'JMT-%'" in sql for _, sql in calls)
    for bad in ("", "%", "a'b", "J"):
        monkeypatch.setattr(sys, "argv", ["x", bad])
        with pytest.raises(SystemExit):
            tool.main()
    assert len(calls) == 4
