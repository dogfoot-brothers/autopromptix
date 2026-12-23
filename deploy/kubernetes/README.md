# Kubernetes

- `base`: one server with SQLite on a volume.
- `with-postgres`: the same with PostgreSQL, and a test run every night at 3:00 (cluster time).

There is no published image. Build it, push it to your registry, and name it in an overlay of your
own, for example `my-cluster/kustomization.yaml`:

```yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namespace: autopromptix
resources:
  - ../with-postgres    # or ../base
images:
  - name: autopromptix
    newName: registry.example.com/autopromptix
    newTag: "2026-12-23"
configMapGenerator:
  - name: autopromptix-functions
    behavior: replace
    files:
      - functions.py=my_app.py
```

Create the namespace and the secrets, then apply it:

```bash
kubectl create namespace autopromptix
kubectl -n autopromptix create secret generic autopromptix \
  --from-literal=OPENAI_API_KEY=... \
  --from-literal=AUTOPROMPTIX_ALLOWED_HOSTS=autopromptix.example.com
# Only for with-postgres. Letters and digits only, since it becomes part of an address.
kubectl -n autopromptix create secret generic autopromptix-postgres \
  --from-literal=password="$(openssl rand -hex 24)"
kubectl apply -k my-cluster
```

Login is required from the start. Add the first user:

```bash
kubectl -n autopromptix exec -it deployment/autopromptix -- \
  autopromptix user add NAME --role admin
```

Try it without an ingress: `kubectl -n autopromptix port-forward service/autopromptix 8001:80`, then
open http://localhost:8001. For your own address, start from
[ingress.example.yaml](ingress.example.yaml).

The server runs as one copy: running optimizations live in its memory, and the test data pools are
files on its volume.

The nightly test sees `functions.py` and the database, but not the pools. Give the functions that it
should test their own `test_cases`.
