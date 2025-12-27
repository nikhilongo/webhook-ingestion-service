.PHONY: up down logs test clean

up:
	docker compose up -d --build

down:
	docker compose down -v

logs:
	docker compose logs -f api

test:
	# Run tests inside the container or locally if env is setup
	# Assuming docker-compose exec or separate run
	# For simplicity, let's run inside a temporary container attached to the same network/volume if needed, 
	# but since it's sqlite, we can just run a new container or exec into running one.
	# But `make test` usually runs tests. 
	# Option 1: Run local pytest (requires local venv)
	# Option 2: Run in docker
	docker compose run --rm api pytest -v

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
