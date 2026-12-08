.PHONY: dev backend frontend test seed benchmark

dev:
	@echo "Start backend: cd backend && uvicorn app.main:app --reload --port 8000"
	@echo "Start frontend: cd frontend && npm run dev"

backend:
	cd backend && uvicorn app.main:app --reload --port 8000

frontend:
	cd frontend && npm run dev

test:
	pytest backend/tests -v

seed:
	python scripts/seed_demo.py

benchmark:
	cd backend && python -m benchmark.run
