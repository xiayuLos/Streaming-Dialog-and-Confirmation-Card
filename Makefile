.PHONY: install dev test build docker

install:
	pip install -r backend/requirements-dev.txt
	cd frontend && npm install

dev:
	python dev.py

test:
	cd backend && python -m pytest -q

build:
	cd frontend && npm run build

docker:
	docker compose up --build
