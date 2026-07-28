# LMDB Navigator

Read-only web UI for browsing [LMDB](https://symas.com/lmdb) databases. Runs in Docker only.

## Features

- Browse keys and values (read-only)
- Search keys (prefix + substring)
- Named sub-database support
- Text, JSON, and hex value views
- Pagination for large databases
- Production-safe mode: `readonly=True`, `lock=False`

## Quick start

```bash
cd ~/Work/lmdb-navigator
cp .env.example .env
# set LMDB_HOST_PATH to the host directory containing data.mdb

docker compose up --build -d
```

Open http://127.0.0.1:8080

The database is mounted **read-only** (`:ro`). The app opens LMDB with `readonly=True, lock=False` — the host writer process is not blocked.

Stop:

```bash
docker compose down
```

## Configuration

Set these in `.env` (used by `docker compose`):

| Variable         | Description                                 | Default |
|------------------|---------------------------------------------|---------|
| `LMDB_HOST_PATH` | Host path to LMDB directory (`data.mdb`)    | —       |
| `PORT`           | Host port mapped to the container           | 8080    |
| `LMDB_MAX_DBS`          | Max number of sub-databases              | 128     |
| `LMDB_MAP_SIZE_FACTOR`  | Map size multiplier over `data.mdb` size | 2.0     |

Inside the container, the database is always mounted at `/data/lmdb`.

### File permissions

The container runs as the unprivileged `app` user. If the LMDB files are owned by another user on the host, make them **world-readable** (`chmod o+r`) or add to `docker-compose.yml`:

```yaml
user: "1001:1001"  # UID:GID of a user with read access
```

## API

- `GET /api/status` — connection status and statistics
- `GET /api/databases` — list of sub-databases
- `GET /api/keys?db=&prefix=&after=&limit=` — paginated keys
- `GET /api/search?db=&q=` — key search
- `GET /api/value?db=&key=` — value (key as base64)
