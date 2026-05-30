REGISTRY   ?= xod442
SIM_IMAGE  ?= $(REGISTRY)/aos-cx-sim:latest
CTL_IMAGE  ?= $(REGISTRY)/aos-cx-controller:latest
NAMESPACE  ?= aos-cx-lab
CLUSTER    ?= aos-cx-lab

.PHONY: cluster build load apply run logs ports clean all

# Create a kind cluster with host port mappings for NodePort access
cluster:
	kind create cluster --name $(CLUSTER) --config kind-config.yaml

# Build both Docker images
build:
	docker build -t $(SIM_IMAGE) sim/
	docker build -t $(CTL_IMAGE) controller/

# Load images into kind (no registry needed)
load:
	kind load docker-image $(SIM_IMAGE) --name $(CLUSTER)
	kind load docker-image $(CTL_IMAGE) --name $(CLUSTER)

# Apply namespace + RBAC + configmap (idempotent)
apply:
	kubectl apply -f k8s/namespace.yaml
	kubectl apply -f k8s/controller-rbac.yaml
	kubectl apply -f k8s/topology-configmap.yaml

# Run the controller job (delete old one first if it exists)
run:
	kubectl delete job topology-controller -n $(NAMESPACE) --ignore-not-found
	kubectl apply -f k8s/controller-job.yaml

# Stream controller logs
logs:
	kubectl logs -n $(NAMESPACE) -l job-name=topology-controller -f --tail=100

# Print the switch access table for Argus
ports:
	@echo ""
	@echo "Switch endpoints (add these to Argus):"
	@echo "---------------------------------------"
	@echo "  spine-1   localhost:18881   admin/admin"
	@echo "  spine-2   localhost:18882   admin/admin"
	@echo "  leaf-1    localhost:18883   admin/admin"
	@echo "  leaf-2    localhost:18884   admin/admin"
	@echo ""

# Delete and recreate cluster from scratch
clean:
	kind delete cluster --name $(CLUSTER)

# One-shot: cluster + build + load + deploy + run
all: cluster build load apply run
