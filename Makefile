REGISTRY   ?= xod442
SIM_IMAGE  ?= $(REGISTRY)/aos-cx-sim:latest
CTL_IMAGE  ?= $(REGISTRY)/aos-cx-controller:latest

.PHONY: all build up down logs ports clean reset push

# Build both Docker images
build:
	docker build -t $(SIM_IMAGE) sim/
	docker build -t $(CTL_IMAGE) controller/

# Start the lab (build first if images missing)
up:
	docker compose up -d
	@echo ""
	@echo "Waiting for topology to wire up..."
	@cid=$$(docker compose ps -q controller); \
	 while [ -z "$$cid" ]; do sleep 1; cid=$$(docker compose ps -q controller); done; \
	 docker wait "$$cid" > /dev/null
	@docker compose logs controller
	@echo ""

# Build + start
all: build up

# Tear down containers (keeps images)
down:
	docker compose down

# Full teardown including images
clean:
	docker compose down --rmi local

# Wipe switch state and re-wire without rebuilding images
reset:
	docker compose restart aos-cx-1 aos-cx-2 aos-cx-3 aos-cx-4
	@echo "Waiting for switches to restart..."
	@sleep 8
	docker compose restart controller
	@cid=$$(docker compose ps -q controller); \
	 while [ -z "$$cid" ]; do sleep 1; cid=$$(docker compose ps -q controller); done; \
	 docker wait "$$cid" > /dev/null
	@docker compose logs controller

# Stream live logs
logs:
	docker compose logs -f

# Push images to Docker Hub
push:
	docker push $(SIM_IMAGE)
	docker push $(CTL_IMAGE)

# Print switch access table
ports:
	@echo ""
	@echo "Switch endpoints:"
	@echo "---------------------------------------------------------"
	@echo "  Switch    REST API               SSH CLI"
	@echo "  aos-cx-1   localhost:18881         ssh admin@localhost -p 22881"
	@echo "  aos-cx-2   localhost:18882         ssh admin@localhost -p 22882"
	@echo "  aos-cx-3    localhost:18883         ssh admin@localhost -p 22883"
	@echo "  aos-cx-4    localhost:18884         ssh admin@localhost -p 22884"
	@echo ""
	@echo "  Credentials: admin / admin"
	@echo ""
