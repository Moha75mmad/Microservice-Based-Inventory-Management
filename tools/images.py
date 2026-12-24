"""Build the Docker images and push them to a local registry that the Kubernetes node pulls from.

    python tools/images.py                          # everything
    python tools/images.py order_service frontend   # only these folders

The registry is one container (warehouse-registry). It answers on ports 5001-5009, so every image keeps the
address in its manifest, such as localhost:5003/order-service. Inside the node "localhost" is the node itself,
so the node gets a small containerd setting that sends those addresses to the registry container.
After a reset of the Kubernetes cluster, run this script again.
"""
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REGISTRY = "warehouse-registry"
PORTS = range(5001, 5010)


def run(*command, stdin=None, check=True):
    done = subprocess.run(command, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode:
        raise SystemExit(f"{' '.join(command[:4])} failed:\n{(done.stderr or done.stdout)[-2000:]}")
    return done.stdout.strip()


def image_addresses():
    """folder: image address, read from the manifests"""
    manifests = [*(REPO / "backend").glob("*/*.yaml"), REPO / "frontend/deployment-ui.yaml"]
    return {m.parent.name: re.search(r"image: (localhost:\d+/[\w-]+)", m.read_text(encoding="utf-8")).group(1) for m in manifests}


def start_registry():
    state = run("docker", "ps", "-a", "--filter", f"name=^{REGISTRY}$", "--format", "{{.State}}")
    if not state:
        ports = [option for port in PORTS for option in ("-p", f"127.0.0.1:{port}:5000")]
        run("docker", "run", "-d", "--name", REGISTRY, "--restart", "unless-stopped", "-v", f"{REGISTRY}:/var/lib/registry", *ports, "registry:2")
    elif state != "running":
        run("docker", "start", REGISTRY)
    if REGISTRY not in run("docker", "network", "inspect", "kind", "--format", "{{range .Containers}}{{.Name}} {{end}}").split():
        run("docker", "network", "connect", "kind", REGISTRY)


def configure_nodes():
    hosts = f'[host."http://{REGISTRY}:5000"]\n  capabilities = ["pull", "resolve"]\n'
    nodes = run("kubectl", "get", "nodes", "-o", "jsonpath={.items[*].metadata.name}").split()
    for node in nodes:
        for port in PORTS:
            folder = f"/etc/containerd/certs.d/localhost:{port}"
            run("docker", "exec", "-i", node, "sh", "-c", f"mkdir -p {folder} && cat > {folder}/hosts.toml", stdin=hosts)
    return nodes


def build_and_push(folder, address):
    path = REPO / "frontend" if folder == "frontend" else REPO / "backend" / folder
    for command in (("docker", "build", "-t", address, str(path)), ("docker", "push", address)):
        for attempt in range(3):        # downloads sometimes break off
            done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if done.returncode == 0:
                break
        else:
            return f"FAILED {folder}: {done.stderr[-1500:]}"
    return f"OK {address}"


def main():
    addresses = image_addresses()
    chosen = sys.argv[1:] or sorted(addresses)
    unknown = set(chosen) - set(addresses)
    if unknown:
        sys.exit(f"Unknown folder: {', '.join(sorted(unknown))}. Use: {', '.join(sorted(addresses))}")
    start_registry()
    print("Registry ready for", ", ".join(configure_nodes()))
    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(lambda folder: build_and_push(folder, addresses[folder]), chosen))
    print("\n".join(results))
    if any(r.startswith("FAILED") for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
