<div align="center">

![Qolqa Logo](https://raw.githubusercontent.com/QOLQA/frontend-qolqa/main/docs/images/logo.png)

# QOLQA Backend

**REST API for document-oriented schema design and metrics calculation**

[![Frontend](https://img.shields.io/badge/frontend-repo-blue?style=for-the-badge)](https://github.com/QOLQA/frontend-qolqa)
[![Backend](https://img.shields.io/badge/backend-repo-blue?style=for-the-badge)](https://github.com/QOLQA/backend-qolqa)
[![Live Demo](https://img.shields.io/badge/demo-live-success?style=for-the-badge)](https://qolqadb.vercel.app/)

[Features](#-features) • [Architecture](#-architecture) • [Getting Started](#-getting-started) • [API Docs](#-api-documentation) • [Tech Stack](#-tech-stack)

</div>

---

## 📖 About

The **Qolqa Backend** is a high-performance REST API built with **FastAPI** that powers the Qolqa schema design tool. It provides:

✅ **Schema persistence** using MongoDB's native document model  
✅ **JWT-based authentication** for secure user sessions  
✅ **Versioning management** for multi-schema comparisons  
✅ **Query validation** for metrics calculation  
✅ **Rate limiting** for resource protection

---

## 🎯 Features

### 1. **Authentication & Authorization**

- JWT-based stateless authentication
- Secure password hashing with `bcrypt`
- Token expiration and refresh handling

### 2. **Solution Management**

- Create and manage schema design solutions
- Support for collections, attributes, and relationships
- Nested attribute structures with validation

### 3. **Versioning System**

- Create alternative schema versions
- Branch from existing designs
- Track version history and relationships

### 4. **Query Management**

- Define and validate queries for metric calculation
- Associate queries with specific schema versions
- Support for complex query patterns

---

## 🏗️ Architecture

The backend follows **Clean Architecture** principles with strict layer separation:

```
domain/               → Pure business logic (framework-agnostic)
├── entities/         → Domain models (Solution, Version, Query, User)
├── enums/            → Domain enumerations (RoleEnum, AuthProviderEnum)
├── errors/           → Domain errors (Missing, Duplicate, Forbidden, etc.)
└── repositories/     → Repository contracts (abstract interfaces)

application/          → Use cases and orchestration
├── use_cases/        → Business logic orchestration (one file per use case)
└── dtos/             → Application DTOs (Commands/Queries, pure dataclasses)

infra/
├── persistence/      → External concerns (database, auth, logging)
│   ├── repositories/ → MongoDB repository implementations
│   ├── documents/    → MongoDB document models (Pydantic)
│   ├── mappers/      → Entity ↔ Document conversion
│   ├── security/     → Password hashing (bcrypt)
│   ├── services/     → External services (Google OAuth)
│   └── jwt.py, token_service.py, password.py, audit.py, db_factory.py, base.py
└── presentation/     → FastAPI HTTP layer
    ├── routers/      → Route handlers (auth, user, admin, solution, version, query)
    ├── dtos/         → Request/Response schemas (Pydantic with HTTP validation)
    ├── dependencies/ → FastAPI Depends (DI for use cases, auth, repositories)
    └── exception_handlers.py → Global exception handlers (domain errors → HTTP)

config/               → Settings, environment, database connection
scripts/              → Standalone maintenance/migration scripts
seeds/                → Template JSON seeds and the idempotent seed script
tests/                → Unit and integration tests (mirror source tree)
```

**Key architectural decisions:**

- **Strict layer isolation**: Domain layer has ZERO dependencies on infrastructure/presentation
- **Dependency Inversion**: Application depends on abstractions (repository interfaces), not concrete implementations
- **DTO separation**: Application DTOs (Commands/Queries) are pure dataclasses; Presentation DTOs (Request/Response) use Pydantic with HTTP validation
- **Clean separation**: Business logic (domain) vs. technical concerns (infra.persistence) vs. HTTP adapters (infra.presentation)
- **Error boundary**: Domain errors raised in repositories; translated to HTTP only in infra.presentation

---

## 🚀 Getting Started

### Prerequisites

- **Python** 3.8+
- **MongoDB** running locally or remotely
- **Git**

### Installation

1. **Clone the repository**

```bash
git clone https://github.com/QOLQA/backend-qolqa.git
cd backend-qolqa
```

2. **Create and activate a virtual environment**

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

3. **Install dependencies**

```bash
pip install -r requirements.txt
```

4. **Set up environment variables**

Copy the example file and configure:

```bash
cp .env.example .env
```

**Minimal `.env` configuration:**

```bash
# Database
DATABASE_URL=mongodb://localhost:27017/qolqa_db
TYPE_DB=mongo

# JWT (CHANGE THIS IN PRODUCTION!)
SECRET_KEY=dev-secret-key-CHANGE-THIS-IN-PRODUCTION-min-32-characters
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=300

# CORS
ALLOWED_ORIGINS=http://localhost:3000,http://localhost:5173
```

5. **Run the server**

```bash
uvicorn main:app --reload
```

The API will be available at **http://localhost:8000**

---

## 📚 API Documentation

Once the server is running, interactive API documentation is available:

- **Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **ReDoc**: [http://localhost:8000/redoc](http://localhost:8000/redoc)

### Main Endpoints

| Endpoint              | Method | Description                      |
| --------------------- | ------ | -------------------------------- |
| `/auth/register`      | POST   | Register a new user              |
| `/auth/login`         | POST   | Login and get JWT token          |
| `/solutions`          | GET    | List all solutions for user      |
| `/solutions`          | POST   | Create a solution (optionally from a `template`) |
| `/solutions/{id}`     | GET    | Get solution details             |
| `/solutions/{id}`     | PUT    | Update solution                  |
| `/solutions/{id}`     | DELETE | Delete solution                  |
| `/templates`          | GET    | List the active project templates |
| `/templates/{slug}`   | GET    | Detail of one active template    |
| `/versions`           | POST   | Create a new version             |
| `/versions/{id}`      | GET    | Get version details              |
| `/queries`            | POST   | Create a query for metrics       |
| `/queries/{id}`       | DELETE | Delete a query                   |

---

## 🧩 Project Templates

A template is a curated starting point for a project: **two contrasting versions**
(v1.0 normalized/referenced, v2.0 embedded/denormalized) plus the queries that make
the difference visible in the comparison metrics. Templates are global — no owner —
and live in the `templates` collection, identified publicly by their `slug`.

### Where the templates live

One JSON file per template in [`seeds/templates/`](seeds/templates), named after its
slug: `ecommerce.json` → `ecommerce`. The seed validates every file with the domain
`TemplateEntity` rules before touching the database, then upserts each template by
`slug`.

```json
{
  "slug": "ecommerce",
  "name": "E-commerce simple",
  "description": "Productos, clientes, pedidos y pagos",
  "order": 1,
  "is_active": true,
  "versions": [
    {
      "description": "project v1.0",
      "purpose": "Normalizada: productos, pedidos y pagos en colecciones separadas unidas por referencias.",
      "submodels": [{ "nodes": [], "edges": [] }]
    },
    {
      "description": "project v2.0",
      "purpose": "Desnormalizada: cada pedido embebe sus ítems, su cliente y su pago para leerse en una sola consulta.",
      "submodels": [{ "nodes": [], "edges": [] }]
    }
  ],
  "queries": [
    { "full_query": "Obtener los pedidos de un cliente con sus productos", "collections": ["orders", "customers"], "highlighted_words": ["pedidos", "cliente", "productos"] }
  ]
}
```

| Field | Rule |
| ----- | ---- |
| `slug` | `^[a-z0-9-]+$`, unique and immutable; must match the file name |
| `name` / `description` | Non-empty |
| `order` | Position in the listing (active templates are sorted by it) |
| `is_active` | `false` hides the template without deleting it |
| `versions[].description` | `<base> vX.Y` — the frontend parses it to number new versions |
| `versions[].purpose` | One sentence explaining how this version differs from the others; required and non-empty |
| `versions[].submodels` | Same `nodes` / `edges` graph as a saved version (no `_id`, no `solution_id`) |
| `versions[].preview` | **Computed by the seed**, never hand-written (see [Running the seed](#running-the-seed)) |
| `queries[]` | Same shape as a saved query: `full_query`, `collections`, `highlighted_words` |

Template queries are **natural-language sentences**, not database syntax: `full_query`
states the question in Spanish and every entry of `highlighted_words` appears
literally in it.

`purpose` is what tells the user why the two options differ — `v1.0` keeps every
collection separate and joins with references, `v2.0` embeds the related
documents — so it is authored next to the graph it describes. `preview` is the
opposite: it is never authored. The seed builds it from `submodels` with the same
function `POST /solutions` runs when saving a version, so a template version and a
project created from it are drawn from identical thumbnail data.

### Listing templates: `GET /templates`

Authenticated with a **Bearer token**, like every other endpoint: any authenticated
user gets the same global catalogue (no owner filter, no 403). Only **active**
templates are returned, ordered by `order`; the response carries the counters instead
of the full graphs, so `_id`, `versions` and `queries` are never exposed.

```json
[
  {
    "slug": "ecommerce",
    "name": "E-commerce simple",
    "description": "Productos, clientes, pedidos y pagos",
    "versions_count": 2,
    "queries_count": 6
  }
]
```

An empty collection — or one where every template has `is_active: false` — returns
`200 []`. The body is **strictly typed**: `slug`, `name` and `description` are
non-empty strings and `versions_count` / `queries_count` are integers `>= 0`, because
the frontend rejects the whole response when a single row is malformed.

To fill or refresh the collection, see [Running the seed](#running-the-seed); to hide a
template without deleting it, set `"is_active": false` in its JSON and run it again.

### Template detail: `GET /templates/{slug}`

Authenticated with a **Bearer token** as well, and also global: any authenticated user
reads the same detail (no owner filter, so no 403). The template is looked up with
`{ slug, is_active: true }`, so an **inactive** template answers exactly like a missing
one. The document is **transformed, never echoed**:

- `versions[].description` is returned as `versions[].name` (the frontend parses it to
  number new versions);
- `versions[].purpose` and `versions[].preview` are copied as stored;
- `versions[].tables` is computed from the version's `submodels` with the same
  `build_tables` view the catalogue uses: one table per top-level node, `fields_count`
  = its own columns + one per embedded document;
- `tables_count` is the table count of the **last** version, the one a new project opens
  on;
- `queries` exposes only `full_query` and `collections`;
- `submodels`, `_id`, `solution_id` and `highlighted_words` are never returned.

```json
{
  "slug": "ecommerce",
  "name": "E-commerce simple",
  "description": "Productos, clientes, pedidos y pagos",
  "versions_count": 2,
  "queries_count": 6,
  "tables_count": 2,
  "versions": [
    {
      "name": "project v1.0",
      "purpose": "Normalizada: productos, pedidos y pagos en colecciones separadas unidas por referencias.",
      "tables": [
        { "name": "customers", "fields_count": 5 },
        { "name": "orders", "fields_count": 5 }
      ],
      "preview": {
        "nodes": [
          { "id": "v1-customers", "x": 80.0, "y": 60.0, "submodel": 0, "cols": 5, "nested_rows": 0 }
        ],
        "edges": [{ "source": "v1-customers", "target": "v1-orders" }],
        "total_nodes": 5
      }
    }
  ],
  "queries": [
    { "full_query": "...", "collections": ["orders", "customers"] }
  ]
}
```

`preview` is the **same shape the project cards use** (`nodes` / `edges` /
`total_nodes`), because it is built with the same `SolutionPreview.from_submodels` a
version runs when it is saved: the frontend draws a template card and a project card
with one component. If a template was seeded before previews were stored, the detail
computes it on read, so the field is always present.

| Case | Status | Body |
| ---- | ------ | ---- |
| Slug with an invalid format (`^[a-z0-9-]+$`) | 422 | `{ "detail": "El formato de la plantilla no es válido (debe cumplir ^[a-z0-9-]+$)" }` |
| Template missing **or** inactive | 404 | `{ "detail": "Plantilla no encontrada" }` |
| No token / invalid token | 401 | `{ "detail": "Not authenticated" }` |

The slug is validated by the use case, not by a route regex, so an invalid slug answers
the plain `detail` **string** above — never FastAPI's list-shaped validation body — and
no database read happens. **Caching:** the response carries
`Cache-Control: private, max-age=300`, because templates only change when the seed runs;
`private` keeps an authenticated body out of shared caches. Errors are never cached.

### Creating a project from a template: `POST /solutions`

`POST /solutions` accepts an optional `template` slug. Without it — or with `null`,
`""` or a blank string — the endpoint behaves **exactly as before**: the project is
created with two empty versions, `project v1.0` and `project v2.0`, and
`last_version_saved` points at `project v1.0`. The tour and "Nuevo proyecto" keep
sending only `name`.

```json
{ "name": "Mi tienda", "template": "ecommerce" }
```

When `template` is present, the active template is cloned into a **new, independent**
project:

1. the slug format (`^[a-z0-9-]+$`) is validated → `422`;
2. the template is read with `{ slug, is_active: true }` → `404` when it is missing or
   inactive;
3. the solution row is created;
4. one version per template version: new `_id`, the new `solution_id`, and the
   `description` / `submodels` copied — the node and edge ids inside the graph are
   kept, because they live inside the version;
5. one query per template query: new `_id` and the new `solution_id`;
6. `last_version_saved` points at the **last** cloned version, and the preview is
   refreshed with the same function used when saving a version, so the project card
   shows its thumbnail;
7. the template document is never written: the project owns its rows and its copy of
   the diagram, so editing the project never affects the template (and updating the
   template never affects projects created from it).

```json
{
  "_id": "6660aa...f3",
  "name": "Mi tienda",
  "user_id": "6660b1...01",
  "last_version_saved": "6660ab...02",
  "src_img": "",
  "last_updated_at": "2026-01-15T10:00:00Z",
  "versions": [],
  "preview": {
    "nodes": [
      { "id": "orders", "x": 120.0, "y": 80.0, "submodel": 0, "cols": 5, "nested_rows": 9 },
      { "id": "customers", "x": 420.0, "y": 80.0, "submodel": 0, "cols": 4, "nested_rows": 0 },
      { "id": "payments", "x": 420.0, "y": 260.0, "submodel": 0, "cols": 3, "nested_rows": 0 }
    ],
    "edges": [
      { "source": "orders", "target": "customers" },
      { "source": "orders", "target": "payments" }
    ],
    "total_nodes": 3
  },
  "versions_count": 2,
  "queries_count": 6
}
```

`versions_count` and `queries_count` are only present when a template was cloned;
without one the body is the same one the API returned before templates existed.
`preview` is the thumbnail of the **last** cloned version (v2.0, the embedded one):
`nodes` lists one entry per table of that version, so `total_nodes` matches it — it
exceeds `len(nodes)` only when the version has more than the 100-node preview cap.

| Case | Status | Body |
| ---- | ------ | ---- |
| `name` empty | 422 | FastAPI validation body (the `name` field) |
| `template` longer than 100 characters | 422 | FastAPI validation body (the `template` field) |
| `template` with an invalid format | 422 | `{ "detail": "El formato de la plantilla no es válido (debe cumplir ^[a-z0-9-]+$)" }` |
| Template missing or inactive | 404 | `{ "detail": "Plantilla no encontrada" }` |
| Failure while cloning | 500 | no partial data (see below) |

**Atomicity by compensation:** the flow does not use a MongoDB transaction. If any
step after the solution insert fails — a version, a query, or the save that persists
`last_version_saved` and the preview — the queries, the versions and the solution
created for that project are deleted (children first) and the failure is re-raised, so
the client receives a `500` and no half-built project is left behind. A failing
cleanup is logged and never masks the original error.

See [Listing templates](#listing-templates-get-templates) for the catalogue and
[Running the seed](#running-the-seed) to load or refresh it.

### Running the seed

```bash
python -m seeds.seed_templates --dry-run   # print what would be created/updated
python -m seeds.seed_templates             # write the changes
```

The seed is **idempotent**: it upserts by slug, so running it N times leaves the same
templates with no duplicates (`updated_at` is refreshed, `created_at` is kept). If any
file is invalid, the whole run aborts before a single write and the error names the
file and the field at fault. The script closes the database connection before exiting
and prints a summary of created/updated templates.

**The preview is computed, never written by hand:** for every version the seed builds
`preview` with `SolutionPreview.from_submodels`, the same function that builds a
project's thumbnail when a version is saved. A `preview` present in a JSON is ignored
and overwritten, so the four files never carry one — only `purpose`, the graph and the
queries are authored.

**Deactivating without deleting:** set `"is_active": false` in the template JSON and
run the seed again. The document stays in the collection but disappears from the
public listing.

Because it is idempotent and validates before writing, the seed can also run as a
deploy step once the database is reachable (the Docker image ships `seeds/`).

---

## 🛠️ Tech Stack

| Technology             | Purpose                            |
| ---------------------- | ---------------------------------- |
| **FastAPI**            | Modern Python web framework        |
| **Uvicorn**            | ASGI server for FastAPI            |
| **MongoDB (Motor)**    | Document-oriented database         |
| **Pydantic**           | Data validation and DTOs           |
| **PyJWT**              | JSON Web Token authentication      |
| **bcrypt**             | Secure password hashing            |
| **SlowAPI**            | Rate limiting middleware           |
| **pytest**             | Testing framework                  |

---

## 🧪 Testing

Run the test suite:

```bash
pytest
```

Run with coverage:

```bash
pytest --cov=. --cov-report=term-missing
```

---

## 🐳 Docker Support

Build and run with Docker:

```bash
docker build -t qolqa-backend .
docker run -p 8000:8000 --env-file .env qolqa-backend
```

---

## 📁 Project Structure

```
backend-qolqa/
├── domain/                 # Domain layer (pure business logic)
│   ├── entities/           # Domain models (Solution, Version, Query, User, Token)
│   ├── enums/              # Domain enums (RoleEnum, AuthProviderEnum)
│   ├── errors.py           # Domain errors (Missing, Duplicate, Forbidden, etc.)
│   └── repositories/       # Repository contracts (interfaces)
├── application/            # Application layer (use cases)
│   ├── use_cases/          # Business logic orchestration (auth, query, solution, version)
│   └── dtos/               # Application DTOs (Commands/Queries, frozen dataclasses)
├── infra/
│   ├── persistence/        # Infrastructure adapters (MongoDB, auth, logging)
│   │   ├── repositories/   # MongoDB implementations (UserRepoImpl, etc.)
│   │   ├── documents/      # MongoDB document models (Pydantic)
│   │   ├── mappers/        # Entity ↔ Document conversion
│   │   ├── security/       # Password hashing (BcryptHasher)
│   │   ├── services/       # External services (GoogleAuthService)
│   │   ├── jwt.py          # JWT creation/validation
│   │   ├── token_service.py # Token assembly with roles & token_version
│   │   ├── password.py     # Password hashing interface
│   │   ├── audit.py        # JSON-lines audit logging
│   │   ├── db_factory.py   # Runtime DB backend resolution
│   │   └── base.py         # Pydantic bases (MongoBaseModel, PyObjectId)
│   └── presentation/       # FastAPI HTTP layer
│       ├── routers/        # Route handlers (auth, user, admin, solution, version, query)
│       ├── dtos/           # Request/Response schemas (Pydantic + HTTP validation)
│       ├── dependencies/   # FastAPI Depends (DI for use cases, auth, repositories)
│       └── exception_handlers.py # Global exception handlers
├── config/                 # Settings and configuration
│   ├── settings.py         # Pydantic Settings (env-driven)
│   ├── mongo.py            # AsyncIOMotorClient singleton
│   ├── sql.py              # Scaffold SQLAlchemy (not functional)
│   └── rate_limiter.py     # SlowAPI limiter config
├── scripts/                # Standalone maintenance/migration scripts (--dry-run support)
├── seeds/                  # Template seed data and seed script
│   ├── templates/          # One JSON per template, named after its slug
│   └── seed_templates.py   # python -m seeds.seed_templates [--dry-run]
├── tests/                  # Test suite (mirrors source tree)
├── main.py                 # Application entry point (composition root)
├── requirements.txt        # Python dependencies
├── Dockerfile              # Docker configuration
├── pytest.ini              # Pytest configuration
└── AGENTS.md               # Code review rules for this project
```

---

## 🔗 Links

- **Live Demo**: [https://qolqadb.vercel.app/](https://qolqadb.vercel.app/)
- **Frontend Repository**: [https://github.com/QOLQA/frontend-qolqa](https://github.com/QOLQA/frontend-qolqa)
- **Backend Repository**: [https://github.com/QOLQA/backend-qolqa](https://github.com/QOLQA/backend-qolqa)
- **Video Demo**: [https://youtu.be/gD1SmnvSrcI](https://youtu.be/gD1SmnvSrcI)

---

## 🎓 Academic Context

This backend is part of research on **NoSQL database schema design**, providing the infrastructure for metrics-driven design evaluation. The API supports the calculation of four key metrics:

- **Access Pattern (AP)** → Query efficiency
- **Recovery Cost (RC)** → Data reconstruction overhead
- **Redundancy (R)** → Data duplication
- **Completeness (C)** → Query coverage

> **Vera-Olivera, H. & Holanda, M. (2024)**. _Métricas para análise de esquemas em banco de dados NoSQL orientado a documentos_. In Anais do XXXIX Simpósio Brasileiro de Bancos de Dados, pages 381–393, Porto Alegre, RS, Brasil. SBC.

---

## 📄 License

This project is open-source and available for academic and professional use.

---

<div align="center">

**Built with ❤️ for better NoSQL database design**

[⬆ Back to top](#qolqa-backend)

</div>
