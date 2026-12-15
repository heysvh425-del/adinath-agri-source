# Adinath Agro ERP

This folder contains the expanded multi-user ERP codebase. It is kept separate from the original FastAPI/SQLite application at the repository root, which remains unchanged.

## Architecture

- React/Vite frontend with an Electron Windows client
- FastAPI backend with SQLAlchemy, Alembic, and PostgreSQL
- PostgreSQL is accessed by the backend; workstations connect through the API

The project source, migrations, tests, environment templates, and deployment documentation are included here. Local `.env` files, database records, QA browser profiles, generated build output, and the Windows installer are excluded.

For backend setup and commands, see [`backend/README.md`](backend/README.md). For desktop deployment, see [`docs/windows-desktop-deployment.md`](docs/windows-desktop-deployment.md).
